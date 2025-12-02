#!/usr/bin/env python3
"""清空 Neo4j 数据库所有节点和关系"""

from neo4j import GraphDatabase

# 从配置文件读取连接信息
import sys
sys.path.insert(0, "/Users/zhaoxiang/Library/CloudStorage/OneDrive-个人/MR.Z  所有资料/MOYAN/MOYAN_AGENT_INFRA")

from modules.memory.application.config import load_memory_config

cfg = load_memory_config()
gs_cfg = (cfg.get("memory", {}) or {}).get("graph_store", {}) or {}

uri = gs_cfg.get("uri")
user = gs_cfg.get("user")
password = gs_cfg.get("password")
database = gs_cfg.get("database", "neo4j")

print(f"Connecting to Neo4j at {uri}, database={database}")

driver = GraphDatabase.driver(uri, auth=(user, password))

with driver.session(database=database) as session:
    # 获取当前节点和关系数量
    result = session.run("MATCH (n) RETURN count(n) as node_count")
    node_count = result.single()["node_count"]
    
    result = session.run("MATCH ()-[r]->() RETURN count(r) as rel_count")
    rel_count = result.single()["rel_count"]
    
    print(f"Current state: {node_count} nodes, {rel_count} relationships")
    
    if node_count > 0 or rel_count > 0:
        print("Deleting all data...")
        session.run("MATCH (n) DETACH DELETE n")
        print("✓ All data deleted")
    else:
        print("✓ Database already empty")

driver.close()
print("\n✓ Neo4j cleanup complete")
