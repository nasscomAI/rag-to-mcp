"""
Temporary diagnostic script — not part of the submission.
Prints raw cosine similarity scores for a query against every retrieved
chunk, so we can see exactly how close to the 0.6 threshold real scores
land before deciding how to fix the over-refusal.

Run: python3 uc-rag/_diagnose_threshold.py
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import rag_server

queries = [
    "What is the flexible working culture?",
    "Can I use my personal phone for work files from home?",
    "Who approves leave without pay?",
    "What is the home office equipment allowance?",
]

embedder = rag_server.get_embedder()
collection = rag_server.get_collection()

for q in queries:
    print(f"\n{'='*70}\nQUERY: {q}")
    query_embedding = embedder.encode([q]).tolist()
    results = collection.query(
        query_embeddings=query_embedding, n_results=5,
        include=["documents", "metadatas", "distances"],
    )
    for doc, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
        score = round(1.0 - dist, 3)
        flag = "PASS" if score >= 0.6 else "below 0.6"
        print(f"  score={score:<6} [{flag:10}]  {meta['doc_name']}::chunk_{meta['chunk_index']}  \"{doc[:70]}...\"")
