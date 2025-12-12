# Copyright (2025) Bytedance Ltd. and/or its affiliates

# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at

#     http://www.apache.org/licenses/LICENSE-2.0

# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
This module defines the VideoGraph class, which is used to represent the video graph.
"""
import random
import logging
import os
from pathlib import Path
import struct

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity
try:
    import matplotlib.pyplot as plt  # type: ignore
except Exception:  # pragma: no cover
    # Matplotlib is optional; avoid import-time hard failure (e.g., NumPy ABI mismatch).
    plt = None  # type: ignore
import base64
from io import BytesIO
from PIL import Image
import numpy as np
import json
try:
    from .memory_processing import parse_video_caption  # type: ignore
except Exception:  # pragma: no cover - fallback for test import
    def parse_video_caption(*args, **kwargs):
        return []

# Unified processing config via application.config.get_processing_config()
from modules.memorization_agent.application.config import get_processing_config

processing_config = get_processing_config()
MAX_RETRIES = processing_config.get("max_retries", 5)
# Configure logging
logger = logging.getLogger(__name__)

class VideoGraph:
    """
    This class defines the VideoGraph class, which is used to represent the video graph.
    """
    def __init__(self, max_img_embeddings=None, max_audio_embeddings=None, img_matching_threshold=None, audio_matching_threshold=None):
        """Initialize a video graph with nodes for faces, voices and text events.
        
        Args:
            max_img_embeddings: Maximum number of image embeddings per face node
            max_audio_embeddings: Maximum number of audio embeddings per voice node
        """
        # Defaults from processing_config.json with safe fallbacks
        if max_img_embeddings is None:
            try:
                max_img_embeddings = int(processing_config.get("vg_max_img_embeddings", 10))
            except Exception:
                max_img_embeddings = 10
        if max_audio_embeddings is None:
            try:
                max_audio_embeddings = int(processing_config.get("vg_max_audio_embeddings", 20))
            except Exception:
                max_audio_embeddings = 20
        if img_matching_threshold is None:
            try:
                img_matching_threshold = float(processing_config.get("img_matching_threshold", 0.3))
            except Exception:
                img_matching_threshold = 0.3
        if audio_matching_threshold is None:
            try:
                audio_matching_threshold = float(processing_config.get("audio_matching_threshold", 0.6))
            except Exception:
                audio_matching_threshold = 0.6

        self.nodes = {}  # node_id -> node object
        self.edges = {}  # (node_id1, node_id2) -> edge weight
        # Maintain ordered text nodes
        self.text_nodes = []  # List of text node IDs in insertion order
        
        self.text_nodes_by_clip = {}
        self.event_sequence_by_clip = {}
        
        self.max_img_embeddings = max_img_embeddings
        self.max_audio_embeddings = max_audio_embeddings
        
        self.img_matching_threshold = img_matching_threshold
        self.audio_matching_threshold = audio_matching_threshold
        
        self.next_node_id = 0

    class Node:
        def __init__(self, node_id, node_type):
            self.id = node_id
            self.type = node_type  # 'img', 'voice', 'episodic' or 'semantic'
            self.embeddings = []
            self.metadata = {}

    def _to_vector(self, embedding):
        if embedding is None:
            return None
        try:
            if isinstance(embedding, (bytes, bytearray)):
                buf = bytes(embedding)
                if len(buf) % 4 != 0 or len(buf) == 0:
                    return None
                return np.frombuffer(buf, dtype="<f4").astype(np.float32)
            import numpy as _np  # type: ignore

            if isinstance(embedding, _np.ndarray):
                return embedding.astype(_np.float32).ravel()
        except Exception:
            return None

        if isinstance(embedding, (list, tuple)):
            if not embedding:
                return None
            first = embedding[0]
            if isinstance(first, (list, tuple, bytes, bytearray)):
                # flatten first element if nested single vector
                if len(embedding) == 1:
                    return self._to_vector(first)
            try:
                return np.array([float(v) for v in embedding], dtype=np.float32)
            except Exception:
                return None
        try:
            return np.array([float(embedding)], dtype=np.float32)
        except Exception:
            return None

    def _prepare_matrix(self, embeddings):
        vectors = []
        dim = None
        for item in embeddings:
            vec = self._to_vector(item)
            if vec is None or vec.size == 0:
                continue
            if dim is None:
                dim = int(vec.size)
            if vec.size != dim:
                continue
            vectors.append(vec.reshape(1, dim))
        if not vectors:
            return np.zeros((0, 0), dtype=np.float32)
        return np.vstack(vectors)
            
    def _average_similarity(self, embeddings1, embeddings2):
        """Calculate average cosine similarity between two lists of embeddings."""
        if not embeddings1 or not embeddings2:
            return 0
            
        # Convert lists to numpy arrays
        emb1_array = np.array(embeddings1)
        emb2_array = np.array(embeddings2)
        
        # Calculate pairwise cosine similarities between all embeddings
        similarities = cosine_similarity(emb1_array, emb2_array)
        
        # Return mean of all pairwise similarities
        return np.mean(similarities)
    
    def _cluster_semantic_nodes(self, nodes, threshold=0.9):
        # Delegated to domain.identity for immutable clustering semantics
        try:
            from modules.memorization_agent.domain.identity import cluster_semantic_nodes
            from modules.memorization_agent.domain.models import GraphEvidence
        except ImportError as e:
            logger.warning(
                "memorization.videograph._cluster_semantic_nodes.import_failed",
                extra={"error_type": type(e).__name__, "error": str(e), "fallback": "identity_clusters"},
            )
            return [i for i, _ in enumerate(nodes)]

        try:
            evidences = []
            for node_id in nodes:
                node = self.nodes.get(node_id)
                if not node:
                    continue
                emb = None
                try:
                    emb = tuple(node.embeddings[0]) if node.embeddings else None
                except (IndexError, AttributeError, TypeError) as e:
                    logger.debug(
                        "memorization.videograph._cluster_semantic_nodes.embedding_extraction_failed",
                        extra={"node_id": node_id, "error_type": type(e).__name__},
                    )
                    emb = None
                text = None
                try:
                    text = (node.metadata.get("contents") or [None])[0]
                except (IndexError, AttributeError, TypeError, KeyError) as e:
                    logger.debug(
                        "memorization.videograph._cluster_semantic_nodes.text_extraction_failed",
                        extra={"node_id": node_id, "error_type": type(e).__name__},
                    )
                    text = None
                evidences.append(
                    GraphEvidence(
                        id=str(node_id),
                        segment_id=None,
                        source_id="videograph",
                        algorithm="semantic_cluster",
                        algorithm_version="v1",
                        confidence=1.0,
                        modality="text",
                        embedding=tuple(emb) if emb is not None else None,
                        text=str(text) if text is not None else None,
                        subtype="semantic",
                    )
                )
            return cluster_semantic_nodes(evidences, threshold=threshold)
        except Exception as e:
            logger.warning(
                "memorization.videograph._cluster_semantic_nodes.clustering_failed",
                extra={"error_type": type(e).__name__, "error": str(e), "fallback": "identity_clusters"},
                exc_info=True,
            )
            return [i for i, _ in enumerate(nodes)]

    # ---- Node/edge modification & search (minimal set used by ops.*) ----

    def add_img_node(self, imgs):
        """Add a new face node with initial image embedding(s).

        imgs: {"embeddings": List[embedding], "contents": List[str]}
        """
        node = self.Node(self.next_node_id, 'img')
        emb = imgs.get('embeddings') or []
        try:
            # keep at most N embeddings
            node.embeddings.extend(list(emb)[: int(self.max_img_embeddings)])
        except Exception:
            node.embeddings.extend(list(emb))
            if len(node.embeddings) > int(self.max_img_embeddings):
                node.embeddings = node.embeddings[: int(self.max_img_embeddings)]
        node.metadata['contents'] = list(imgs.get('contents') or [])
        self.nodes[self.next_node_id] = node
        self.next_node_id += 1
        logger.debug(f"Image node added with ID {node.id}")
        return node.id

    def add_voice_node(self, audios):
        """Add a new voice node with initial audio embedding(s).

        audios: {"embeddings": List[embedding], "contents": List[str]}
        """
        node = self.Node(self.next_node_id, 'voice')
        emb = audios.get('embeddings') or []
        try:
            node.embeddings.extend(list(emb)[: int(self.max_audio_embeddings)])
        except Exception:
            node.embeddings.extend(list(emb))
            if len(node.embeddings) > int(self.max_audio_embeddings):
                node.embeddings = node.embeddings[: int(self.max_audio_embeddings)]
        node.metadata['contents'] = list(audios.get('contents') or [])
        self.nodes[self.next_node_id] = node
        self.next_node_id += 1
        logger.debug(f"Voice node added with ID {node.id}")
        return node.id

    def add_semantic_node(self, metadata):
        node = self.Node(self.next_node_id, 'semantic')
        meta = dict(metadata or {})
        contents = meta.pop("contents", [])
        if not isinstance(contents, list):
            contents = [contents]
        node.metadata.update(meta)
        node.metadata['contents'] = [str(c) for c in contents if c is not None]
        clip_id = node.metadata.get("clip_id")
        self.nodes[self.next_node_id] = node
        self.text_nodes.append(node.id)
        if clip_id is not None:
            self.text_nodes_by_clip.setdefault(clip_id, []).append(node.id)
        self.next_node_id += 1
        logger.debug(f"Semantic node added with ID {node.id}")
        return node.id

    def add_episodic_node(self, metadata):
        node = self.Node(self.next_node_id, 'episodic')
        meta = dict(metadata or {})
        contents = meta.pop("contents", [])
        if not isinstance(contents, list):
            contents = [contents]
        node.metadata.update(meta)
        node.metadata['contents'] = [str(c) for c in contents if c is not None]
        clip_id = node.metadata.get("clip_id")
        timestamp = node.metadata.get("timestamp", 0.0)
        self.nodes[self.next_node_id] = node
        self.text_nodes.append(node.id)
        if clip_id is not None:
            self.text_nodes_by_clip.setdefault(clip_id, []).append(node.id)
            seq = self.event_sequence_by_clip.setdefault(clip_id, [])
            seq.append(node.id)
            try:
                seq.sort(key=lambda nid: float(getattr(self.nodes.get(nid), "metadata", {}).get("timestamp", 0.0)))
            except Exception:
                pass
        node.metadata.setdefault("timestamp", timestamp)
        self.next_node_id += 1
        logger.debug(f"Episodic node added with ID {node.id}")
        return node.id

    def update_node(self, node_id, update_info):
        """Update an existing node with new embeddings/contents applying sampling limits."""
        if node_id not in self.nodes:
            raise ValueError(f"Node {node_id} not found")
        node = self.nodes[node_id]
        node.metadata.setdefault('contents', [])
        node.metadata['contents'].extend(list(update_info.get('contents') or []))

        embeddings = list(update_info.get('embeddings') or [])
        if node.type == 'img':
            max_emb = int(self.max_img_embeddings)
        elif node.type == 'voice':
            max_emb = int(self.max_audio_embeddings)
        else:
            raise ValueError("Node type must be either 'img' or 'voice' to add embeddings")

        all_embeddings = list(node.embeddings) + embeddings
        if len(all_embeddings) > max_emb:
            try:
                node.embeddings = random.sample(all_embeddings, max_emb)
            except Exception:
                # fallback deterministic truncation
                node.embeddings = all_embeddings[:max_emb]
        else:
            node.embeddings = all_embeddings
        logger.debug(f"Node {node_id} updated; embeddings={len(node.embeddings)} (cap={max_emb})")
        return True

    def _pairwise_mean_cosine(self, A, B) -> float:
        if not A or not B:
            return 0.0
        try:
            a = self._prepare_matrix(A)
            b = self._prepare_matrix(B)
            if a.size == 0 or b.size == 0:
                return 0.0
            sim = cosine_similarity(a, b)
            return float(np.mean(sim))
        except Exception:
            return 0.0

    def search_img_nodes(self, img_info):
        """Return list of (node_id, score) for 'img' nodes above threshold."""
        query_embs = list(img_info.get('embeddings') or [])
        results = []
        for nid, node in self.nodes.items():
            if node.type != 'img':
                continue
            score = self._pairwise_mean_cosine(query_embs, node.embeddings)
            if score >= float(self.img_matching_threshold):
                results.append((nid, score))
        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def search_voice_nodes(self, audio_info):
        """Return list of (node_id, score) for 'voice' nodes above threshold."""
        query_embs = list(audio_info.get('embeddings') or [])
        results = []
        for nid, node in self.nodes.items():
            if node.type != 'voice':
                continue
            score = self._pairwise_mean_cosine(query_embs, node.embeddings)
            if score >= float(self.audio_matching_threshold):
                results.append((nid, score))
        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def add_edge(self, node_id1, node_id2, weight=1.0):
        if node_id1 not in self.nodes or node_id2 not in self.nodes:
            return False
        self.edges[(node_id1, node_id2)] = float(weight)
        self.edges[(node_id2, node_id1)] = float(weight)
        return True

    def get_connected_nodes(self, node_id, type=['img', 'voice', 'episodic', 'semantic']):
        connected = set()
        for (a, b), _w in list(self.edges.items()):
            if a == node_id and self.nodes.get(b, None) and self.nodes[b].type in type:
                connected.add(b)
            elif b == node_id and self.nodes.get(a, None) and self.nodes[a].type in type:
                connected.add(a)
        return list(connected)
