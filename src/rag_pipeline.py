from sentence_transformers import SentenceTransformer
import chromadb
import numpy as np
import re
import os

# Cache the embedder globally to avoid reloading
_cached_embedder = None

def get_embedder():
    """Get cached sentence transformer embedder"""
    global _cached_embedder
    if _cached_embedder is None:
        _cached_embedder = SentenceTransformer("all-MiniLM-L6-v2")
    return _cached_embedder

def build_vectorstore(
    chunks,  # List of dicts: [{'section': ..., 'body': ..., 'page': ..., 'type': ...}, ...]
    collection_name="paper_chunks",
    persist_path="/app/chromadb"
):
    """Build ChromaDB vector store from document chunks"""
    try:
        os.makedirs(persist_path, exist_ok=True)
        client = chromadb.PersistentClient(path=persist_path)
        
        # Always clear collection for fresh indexing (avoid stale data!)
        try:
            client.delete_collection(collection_name)
        except Exception:
            pass
        
        collection = client.get_or_create_collection(collection_name)
        embedder = get_embedder()
        
        ids, texts, metadatas = [], [], []
        
        for i, c in enumerate(chunks):
            if not isinstance(c, dict) or 'body' not in c:
                continue

            # Ensure normalization for robust Table/Figure lookups:
            chunk_type = c.get("type", "section").lower()
            # Reconstruct section to strict format: "Table N", "Figure M"
            section_label = c.get("section", "")
            if chunk_type == "table" and not re.match(r"^Table \d+$", section_label):
                section_label = f"Table {i+1}"
            if chunk_type == "figure" and not re.match(r"^Figure \d+$", section_label):
                section_label = f"Figure {i+1}"

            ids.append(f"chunk-{i}")
            texts.append(c["body"])
            meta = {
                "section": section_label,
                "page": str(c.get("page", "")),
                "type": chunk_type,
                "img_path": c.get("img_path", ""),
            }
            if "caption" in c:
                meta["caption"] = c["caption"]
            metadatas.append(meta)
        
        if not texts:
            print("Warning: No valid chunks found to embed")
            return collection
            
        print(f"Embedding {len(texts)} chunks...")
        embeddings = embedder.encode(
            texts, 
            show_progress_bar=True, 
            batch_size=32, 
            convert_to_numpy=True
        )

        collection.add(
            ids=ids,
            documents=texts,
            metadatas=metadatas,
            embeddings=embeddings.tolist()
        )
        
        print(f"Vector store built with {len(texts)} chunks")
        return collection
        
    except Exception as e:
        print(f"Error building vector store: {e}")
        return None

def query_vectorstore(
    collection,
    user_query,
    all_chunks,  # Required for reference lookup, pass full chunks list
    top_k=5
):
    """Query the vector store with special handling for table/figure references"""
    try:
        if collection is None:
            return []
            
        embedder = get_embedder()
        query_emb = embedder.encode(user_query)
        
        special_chunks = []
        already_added = set()

        # Enhanced, case-stable Table/Figure matching pattern
        patterns = [
            r'\b(Table|Figure)\s*(\d+)\b',   # Table 1, Figure 2
            r'\b(Tab|Fig)\.?\s*(\d+)\b',     # Tab. 1, Fig 2
        ]
        
        for pattern in patterns:
            matches = re.findall(pattern, user_query, re.IGNORECASE)
            for label, num in matches:
                normalized_label = "table" if label.lower().startswith("tab") or label.lower().startswith("table") else "figure"
                # Always match on "Table N"/"Figure N" in section
                for chunk in all_chunks:
                    chunk_type = chunk.get("type", "section").lower()
                    chunk_section = chunk.get("section", "")
                    # Strict match (avoid partials):
                    if (chunk_type == normalized_label and
                        re.fullmatch(rf"{normalized_label.capitalize()} {num}", chunk_section, re.IGNORECASE) and
                        (normalized_label, num) not in already_added
                    ):
                        special_chunks.append({
                            "section": chunk_section,
                            "page": chunk.get("page", ""),
                            "text": chunk.get("body", chunk.get("caption", "")),
                            "type": normalized_label,
                            "caption": chunk.get("caption", ""),
                            "distance": 0.0,
                            "img_path": chunk.get("img_path", "")
                        })
                        already_added.add((normalized_label, num))
                        break
        
        # Semantic search for general queries
        try:
            res = collection.query(
                query_embeddings=[query_emb.tolist()],
                n_results=top_k
            )
            
            semantic_results = []
            if res["documents"] and res["metadatas"] and res["distances"]:
                for i in range(len(res["documents"][0])):
                    doc = res["documents"][0][i]
                    meta = res["metadatas"][0][i] if res["metadatas"][0] else {}
                    dist = res["distances"][0][i] if res["distances"][0] else 1.0
                    
                    semantic_results.append({
                        "section": meta.get("section", ""),
                        "page": meta.get("page", ""),
                        "text": doc,
                        "type": meta.get("type", "section"),
                        "caption": meta.get("caption", ""),
                        "distance": dist,
                        "img_path": meta.get("img_path", "")
                    })
        except Exception as e:
            print(f"Error in semantic search: {e}")
            semantic_results = []
        
        # Remove duplicates by chunk's (section, type)
                # Remove duplicates by chunk's (section, type)
        special_sections = {(r["section"], r["type"]) for r in special_chunks}
        filtered_semantic = [
            r for r in semantic_results 
            if (r["section"], r["type"]) not in special_sections
        ]
        
        # ---- Add Abstract/Introduction Patch Here ----
        research_q_keywords = [
            "main research question", "objective", "goal", "purpose",
            "summary", "contribution", "motivation", "main question", "main aim"
        ]
        if any(k in user_query.lower() for k in research_q_keywords):
            abs_intro_chunks = []
            for chunk in all_chunks:
                sect = chunk.get("section", "").lower()
                if "abstract" in sect or "introduction" in sect:
                    abs_intro_chunks.append({
                        "section": chunk.get("section", ""),
                        "page": chunk.get("page", ""),
                        "text": chunk.get("body", chunk.get("caption", "")),
                        "type": chunk.get("type", "section"),
                        "caption": chunk.get("caption", ""),
                        "distance": 0.0,
                        "img_path": chunk.get("img_path", "")
                    })
            if not abs_intro_chunks and all_chunks:
                c = all_chunks[0]
                abs_intro_chunks = [{
                    "section": c.get("section", ""),
                    "page": c.get("page", ""),
                    "text": c.get("body", c.get("caption", "")),
                    "type": c.get("type", "section"),
                    "caption": c.get("caption", ""),
                    "distance": 0.0,
                    "img_path": c.get("img_path", "")
                }]
            abs_intro_keys = set((x["section"], x["type"]) for x in abs_intro_chunks)
            filtered_semantic = [
                r for r in filtered_semantic
                if (r["section"], r["type"]) not in abs_intro_keys
            ]
            filtered_semantic = abs_intro_chunks + filtered_semantic
        # ---- End Patch ----
        
        return special_chunks + filtered_semantic

        
    except Exception as e:
        print(f"Error querying vector store: {e}")
        return []

def clear_vectorstore(collection_name="paper_chunks", persist_path="/app/chromadb"):
    """Clear existing vector store"""
    try:
        client = chromadb.PersistentClient(path=persist_path)
        client.delete_collection(collection_name)
        print(f"Cleared vector store: {collection_name}")
    except Exception as e:
        print(f"Error clearing vector store: {e}")

# Example/test usage
if __name__ == "__main__":
    from chunker import extract_chunks
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python rag_pipeline.py <pdf_path>")
        sys.exit(1)
    
    sections, tables, figures = extract_chunks(sys.argv[1])

    # Ensure unified chunk list is standardized!
    all_chunks = (
        sections +
        [{**t, "body": t["caption"], "section": f"Table {i+1}", "type": "table"} for i, t in enumerate(tables)] +
        [{**f, "body": f["caption"], "section": f"Figure {i+1}", "type": "figure", "img_path": f.get("img_path")} for i, f in enumerate(figures)]
    )
    
    print(f"Total chunks: {len(all_chunks)} (Sections: {len(sections)}, Tables: {len(tables)}, Figures: {len(figures)})")
    
    chroma_collection = build_vectorstore(all_chunks, collection_name="test_paper")
    
    if chroma_collection:
        test_queries = [
            "What does Table 2 show?",
            "Summarize Figure 1", 
            "What are the main results?",
            "Show me Tab 1",
            "Fig. 3 analysis"
        ]
        
        for q in test_queries:
            print("=" * 50)
            print(f"Query: {q}")
            results = query_vectorstore(chroma_collection, q, all_chunks, top_k=3)
            for i, r in enumerate(results[:3], 1):
                result_type = r["type"].capitalize()
                section = r["section"]
                page = r["page"]
                preview = r["text"][:150].replace('\n', ' ')
                print(f"\n{i}. [{result_type}] {section} (Page {page})")
                if r["type"] in ("table", "figure"):
                    if r.get("caption"):
                        print(f"Caption: {r['caption'][:100]}...")
                    if r.get("img_path") and r["type"] == "figure":
                        print(f"Image: {r['img_path']}")
                print(f"Text: {preview}...")
                print(f"Relevance: {1 - r['distance']:.3f}")
    else:
        print("Failed to build vector store")
