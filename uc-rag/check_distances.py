import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

client = chromadb.PersistentClient(path='./chroma_db', settings=Settings(allow_reset=True))
collection = client.get_collection('policy_docs')
embedder = SentenceTransformer('all-MiniLM-L6-v2')

queries = [
    'Who approves leave without pay?',
    'Can I use my personal phone for work files from home?',
    'What is the flexible working culture?',
    'What is the home office equipment allowance?',
]

for q in queries:
    qe = embedder.encode([q]).tolist()
    results = collection.query(query_embeddings=qe, n_results=3, include=['documents', 'metadatas', 'distances'])
    print(f'\nQuery: {q}')
    for doc, meta, dist in zip(results['documents'][0], results['metadatas'][0], results['distances'][0]):
        sim = 1.0 - dist / 2.0
        print(f'  {meta["doc_name"]}::chunk_{meta["chunk_index"]}  L2={dist:.4f}  sim={sim:.4f}')
