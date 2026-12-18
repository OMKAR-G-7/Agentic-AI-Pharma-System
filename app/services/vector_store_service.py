from pathlib import Path

import chromadb


# Project paths
BASE_DIR = Path(__file__).resolve().parents[2]
VECTOR_DB_PATH = BASE_DIR / "data" / "regulatory_db"

# Configuration
COLLECTION_NAME = "pharmagent_regulatory_evidence"
BATCH_SIZE = 32

# Persistent ChromaDB client
client = chromadb.PersistentClient(
    path=str(VECTOR_DB_PATH)
)

# Load collection
collection = client.get_or_create_collection(
    name=COLLECTION_NAME,
    metadata={"hnsw:space": "cosine"}
)

def index_regulatory_chunks(
    chunks: list[dict],
) -> dict:
    """
    Generate embeddings and store regulatory chunks in ChromaDB.
    """

    if not chunks:
        return {
            "status": "NO_DATA",
            "indexed_count": 0,
            "message": "No regulatory chunks supplied."
        }

    from app.services.embedding_service import generate_embeddings

    indexed_count = 0

    for start in range(0, len(chunks), BATCH_SIZE):

        batch = chunks[start:start + BATCH_SIZE]

        documents = [
            item["content"]
            for item in batch
        ]

        ids = [
            item["chunk_id"]
            for item in batch
        ]

        metadatas = [
            {
                "source_name": item["source_name"],
                "source_url": item["source_url"],
                "jurisdiction": item["jurisdiction"],
                "page_number": (
                    item["page_number"]
                    if item["page_number"] is not None
                    else -1
                )
            }
            for item in batch
        ]

        embeddings = generate_embeddings(documents)

        collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            embeddings=embeddings
        )

        indexed_count += len(batch)

    return {
        "status": "SUCCESS",
        "indexed_count": indexed_count,
        "collection_name": COLLECTION_NAME,
        "total_documents": collection.count()
    }


def search_regulatory_evidence(
    query: str,
    jurisdiction: str = "IN",
    top_k: int = 5,
    max_distance: float = 0.40
) -> list[dict]:
    """
    Retrieve semantically relevant regulatory evidence.
    """

    if not query.strip():
        raise ValueError("Search query cannot be empty.")

    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    document_count = collection.count()
    if document_count == 0:
        return []

    from app.services.embedding_service import generate_query_embedding

    results = collection.query(
        query_embeddings=[generate_query_embedding(query)],
        n_results=min(top_k, document_count),
        where={"jurisdiction": jurisdiction.upper()},
        include=["documents", "metadatas", "distances"]
    )

    evidence = []

    if not results["ids"] or not results["ids"][0]:
        return evidence

    for index, document_id in enumerate(results["ids"][0]):

        metadata = results["metadatas"][0][index]
        distance = results["distances"][0][index]

        if distance > max_distance:
            continue

        evidence.append({
            "chunk_id": document_id,
            "content": results["documents"][0][index],
            "source_name": metadata["source_name"],
            "source_url": metadata["source_url"],
            "jurisdiction": metadata["jurisdiction"],
            "page_number": (
                metadata["page_number"]
                if metadata["page_number"] != -1
                else None
            ),
            "distance": distance
        })

    return evidence
