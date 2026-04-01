import json

# Read the graph data
with open('benchmark/outputs/v2_tkg_experiment/tkg_graph_full.json', 'r', encoding='utf-8') as f:
    graph_data = json.load(f)

# HTML template with embedded data
html_template = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MOYAN V2 TKG Benchmark Visualization - conv-26 + conv-30</title>
    <script type="text/javascript" src="https://unpkg.com/vis-network/standalone/umd/vis-network.min.js"></script>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            margin: 0;
            padding: 0;
            display: flex;
            height: 100vh;
            background-color: #f8f9fa;
        }}
        #container {{
            flex: 3;
            height: 100%;
            background-color: #fff;
            position: relative;
        }}
        #sidebar {{
            flex: 1;
            display: flex;
            flex-direction: column;
            background-color: #f8f9fa;
            box-shadow: -4px 0 12px rgba(0,0,0,0.03);
            min-width: 380px;
            max-width: 480px;
            overflow-y: auto;
        }}
        #sidebar-header {{
            padding: 20px 24px;
            border-bottom: 1px solid #e5e7eb;
            background: #fff;
        }}
        #sidebar-content {{
            padding: 24px;
        }}
        h1 {{
            font-size: 20px;
            margin: 0 0 5px 0;
            font-weight: 700;
        }}
        .subtitle {{
            font-size:12px;
            color: #6b7280;
        }}
        h2 {{
            font-size: 14px;
            margin: 25px 0 12px 0;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            border-left: 3px solid #3b82f6;
            padding-left: 8px;
        }}
        .card {{
            background: white;
            padding: 14px;
            border-radius: 8px;
            box-shadow: 0 1px 2px rgba(0,0,0,0.05);
            margin-bottom: 12px;
            border: 1px solid #e5e7eb;
        }}
        .card h3 {{
            margin: 0 0 6px 0;
            font-size: 14px;
            font-weight: 600;
        }}
        .card p {{
            font-size: 12px;
            line-height: 1.5;
            color: #4b5563;
            margin: 0;
        }}
        .stats {{
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 10px;
            margin-bottom: 20px;
        }}
        .stat-box {{
            background: #fff;
            border: 1px solid #e5e7eb;
            border-radius: 6px;
            padding: 12px;
        }}
        .stat-label {{
            font-size: 11px;
            color: #6b7280;
            text-transform: uppercase;
            font-weight: 600;
        }}
        .stat-value {{
            font-size: 24px;
            font-weight: 700;
            color: #111827;
        }}
        #network-loading {{
            position: absolute;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: rgba(255,255,255,0.95);
            padding: 16px 32px;
            border-radius: 8px;
            box-shadow: 0 4px 20px rgba(0,0,0,0.1);
        }}
    </style>
</head>
<body>
    <div id="container">
        <div id="network-loading">正在渲染 TKG 图谱...</div>
        <div id="mynetwork" style="width: 100%; height: 100%;"></div>
    </div>

    <div id="sidebar">
        <div id="sidebar-header">
            <h1>MOYAN V2 TKG Benchmark</h1>
            <p class="subtitle">
                LoCoMo conv-26 + conv-30 实际数据<br>
                Total: {node_count} nodes, {edge_count} edges
            </p>
        </div>

        <div id="sidebar-content">
            <div class="stats">
                <div class="stat-box">
                    <div class="stat-label">MediaSegment</div>
                    <div class="stat-value">{mediasegment_count}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">Utterance</div>
                    <div class="stat-value">{utterance_count}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">Event</div>
                    <div class="stat-value">{event_count}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">Entity</div>
                    <div class="stat-value">{entity_count}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">Knowledge</div>
                    <div class="stat-value">{knowledge_count}</div>
                </div>
                <div class="stat-box">
                    <div class="stat-label">TimeSlice</div>
                    <div class="stat-value">{timeslice_count}</div>
                </div>
            </div>

            <h2>图谱层级 (TKG Layers)</h2>

            <div class="card">
                <h3>Layer 1: 物理层 (Physical)</h3>
                <p>MediaSegment (2 sessions), TimeSlice (2 granularity-0)</p>
            </div>

            <div class="card">
                <h3>Layer 2: 证据层 (Evidence)</h3>
                <p>UtteranceEvidence (46 utterances total)</p>
            </div>

            <div class="card">
                <h3>Layer 3: 认知层 (Cognition)</h3>
                <p>Event (46), Entity (4: Caroline, Melanie, Gina, Jon), Knowledge (8)</p>
            </div>

            <h2>关键知识 (Key Knowledge)</h2>

            <div class="card">
                <h3>Conv-26 (Caroline & Melanie)</h3>
                <p><strong>Fact:</strong> Caroline attended LGBTQ support group on May 7, 2023</p>
                <p><strong>Task:</strong> Caroline plans to continue education</p>
                <p><strong>Preference:</strong> Interested in counseling/mental health</p>
            </div>

            <div class="card">
                <h3>Conv-30 (Jon & Gina)</h3>
                <p>Knowledge extraction returned empty (see Benchmark Report)</p>
            </div>

            <h2>图谱特性 (Graph Features)</h2>

            <div class="card">
                <h3>✓ 时空连续性</h3>
                <p>从 MediaSegment → Utterance → Event 层层支撑</p>
            </div>

            <div class="card">
                <h3>✓ 知识溯源</h3>
                <p>每个 Knowledge 节点通过 DERIVED_FROM 和 SUPPORTED_BY 追溯到原始发言</p>
            </div>

            <div class="card">
                <h3>✓ 实体关联</h3>
                <p>Entity 节点通过 INVOLVES 关联到事件，形成人物行为网</p>
            </div>
        </div>
    </div>

    <script type="text/javascript">
        // Layer Y positions (from top to bottom)
        const LAYER_Y = {{
            3: -300,  // Cognition (Top): Event, Entity, Knowledge
            2: 100,   // Evidence (Middle): UtteranceEvidence
            1: 500    // Physical (Bottom): MediaSegment, TimeSlice
        }};

        // Assign layers based on node type
        function getLayer(label) {{
            if (label === 'MediaSegment' || label === 'TimeSlice') return 1;
            if (label === 'UtteranceEvidence') return 2;
            if (label === 'Event' || label === 'Entity' || label === 'Knowledge') return 3;
            return 2; // default
        }}

        // Embedded graph data
        const graphData = {graph_data_json};

        // Counter for each node type
        const typeCounters = {{}};

        const allNodes = graphData.nodes.map((n, idx) => {{
            const label = n.labels[0];
            let group = label.toLowerCase();
            const layer = getLayer(label);
            
            // Initialize counter for this type
            if (!typeCounters[label]) typeCounters[label] = 0;
            typeCounters[label]++;
            
            // Simplified display label: just type + number
            let displayLabel = '';
            switch(label) {{
                case 'MediaSegment':
                    // Extract session name from source_id
                    const sessionName = n.props.source_id ? n.props.source_id.split('::')[1] : 'unknown';
                    displayLabel = `Segment\\n(${{sessionName}})`;
                    break;
                case 'UtteranceEvidence':
                    displayLabel = `Utterance ${{typeCounters[label]}}`;
                    break;
                case 'Event':
                    displayLabel = `Event ${{typeCounters[label]}}`;
                    break;
                case 'Entity':
                    displayLabel = n.props.manual_name || `Entity ${{typeCounters[label]}}`;
                    break;
                case 'Knowledge':
                    displayLabel = `Knowledge ${{typeCounters[label]}}`;
                    break;
                case 'TimeSlice':
                    displayLabel = `TimeSlice ${{typeCounters[label]}}`;
                    break;
                default:
                    displayLabel = `${{label}} ${{typeCounters[label]}}`;
            }}
            
            // Build detailed title for hover
            let titleText = `=== ${{label}} ===\\n`;
            if (n.props.raw_text) {{
                titleText += `Text: ${{n.props.raw_text}}\\n`;
            }}
            if (n.props.summary) {{
                titleText += `Summary: ${{n.props.summary}}\\n`;
            }}
            if (n.props.source_id) {{
                titleText += `Source: ${{n.props.source_id}}\\n`;
            }}
            if (n.props.t_media_start !== undefined) {{
                titleText += `Time: ${{n.props.t_media_start}}s - ${{n.props.t_media_end}}s\\n`;
            }}
            titleText += `\\nFull Properties:\\n${{JSON.stringify(n.props, null, 2)}}`;
            
            // Distribute X based on time for temporal nodes, or index for others
            let x = idx * 100 - 3000; // More spread out
            if (n.props.t_media_start !== undefined) {{
                x = n.props.t_media_start * 3 - 1500; // Use timeline for temporal nodes
            }}
            
            // For MediaSegment, separate conv-26 and conv-30 more clearly
            if (label === 'MediaSegment') {{
                if (n.props.source_id && n.props.source_id.includes('conv-26')) {{
                    x = -1500; // Left side
                }} else if (n.props.source_id && n.props.source_id.includes('conv-30')) {{
                    x = 1500;  // Right side
                }}
            }}
            
            return {{
                id: n.id,
                label: displayLabel,
                group: group,
                title: titleText,
                x: x,
                y: LAYER_Y[layer],
                fixed: {{ x: false, y: true }}  // Lock Y, allow X movement
            }};
        }});

        const allEdges = graphData.rels.map(r => ({{
            from: r.from,
            to: r.to,
            label: r.type,
            arrows: 'to',
            title: r.type,
            smooth: {{ type: 'cubicBezier', forceDirection: 'vertical', roundness: 0.5 }}
        }}));

        const nodes = new vis.DataSet(allNodes);
        const edges = new vis.DataSet(allEdges);

        const container = document.getElementById('mynetwork');
        const data = {{ nodes: nodes, edges: edges }};
        const options = {{
            nodes: {{
                shape: 'dot',
                size: 15,
                font: {{ size: 11, color: '#333' }},
                borderWidth: 2,
                shadow: true
            }},
            edges: {{
                width: 1.5,
                smooth: {{ type: 'cubicBezier', forceDirection: 'vertical', roundness: 0.5 }},
                font: {{ size: 9, align: 'middle', background: 'white' }},
                color: {{ color: '#94a3b8' }}
            }},
            groups: {{
                mediasegment: {{ color: {{ background: '#E0E7FF', border: '#6366F1' }}, shape: 'box', size: 25 }},
                timeslice: {{ color: {{ background: '#F3E8FF', border: '#A855F7' }}, shape: 'hexagon', size: 20 }},
                utteranceevidence: {{ color: {{ background: '#DCFCE7', border: '#22C55E' }}, size: 12 }},
                entity: {{ color: {{ background: '#FEF3C7', border: '#F59E0B' }}, size: 30 }},
                event: {{ color: {{ background: '#FEE2E2', border: '#EF4444' }}, shape: 'diamond', size: 20 }},
                knowledge: {{ color: {{ background: '#E0F2FE', border: '#0EA5E9' }}, shape: 'box', size: 25 }}
            }},
            physics: {{
                enabled: false  // Disable physics for fixed layered layout
            }},
            interaction: {{
                dragNodes: true,
                zoomView: true,
                dragView: true,
                hover: true
            }},
            layout: {{
                hierarchical: false
            }}
        }};

        const network = new vis.Network(container, data, options);
        document.getElementById('network-loading').style.display = 'none';
        
        // Fit view after 500ms
        setTimeout(() => {{
            network.fit({{
                animation: {{
                    duration: 1000,
                    easingFunction: 'easeInOutQuad'
                }}
            }});
        }}, 500);
    </script>
</body>
</html>
'''

# Count node types
node_counts = {}
for node in graph_data['nodes']:
    label = node['labels'][0]
    node_counts[label] = node_counts.get(label, 0) + 1

# Generate HTML with embedded data
html_output = html_template.format(
    node_count=len(graph_data['nodes']),
    edge_count=len(graph_data['rels']),
    mediasegment_count=node_counts.get('MediaSegment', 0),
    utterance_count=node_counts.get('UtteranceEvidence', 0),
    event_count=node_counts.get('Event', 0),
    entity_count=node_counts.get('Entity', 0),
    knowledge_count=node_counts.get('Knowledge', 0),
    timeslice_count=node_counts.get('TimeSlice', 0),
    graph_data_json=json.dumps(graph_data)
)

# Write to file
with open('benchmark/outputs/v2_tkg_experiment/tkg_vis.html', 'w', encoding='utf-8') as f:
    f.write(html_output)

print(f"✅ Generated tkg_vis.html with {len(graph_data['nodes'])} nodes and {len(graph_data['rels'])} edges embedded")
print(f"Node breakdown: {node_counts}")
