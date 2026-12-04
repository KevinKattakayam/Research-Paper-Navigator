from sentence_transformers import SentenceTransformer
import numpy as np

# Cache the embedder globally to avoid reloading
_cached_embedder = None

def get_embedder():
    """Get cached sentence transformer embedder"""
    global _cached_embedder
    if _cached_embedder is None:
        _cached_embedder = SentenceTransformer("all-MiniLM-L6-v2")
    return _cached_embedder

def cross_reference(query, rag_collection, section_map, query_type="experiment", top_k=3):
    """
    Cross-references related content for a user question.
    - query: user query ("What experiment supports the conclusion?")
    - rag_collection: Not used in current implementation, kept for compatibility
    - section_map: mapping (dict) section_name -> list of chunk dicts
    - query_type: "experiment", "methods", "results", etc.
    - top_k: number of references to return
    Returns: list of dicts [{section, page, body, similarity}, ...]
    """
    try:
        embedder = get_embedder()
        query_emb = embedder.encode(query)

        # Enhanced query type matching - more flexible keyword search
        query_keywords = {
            "experiment": ["experiment", "experimental", "methodology", "method", "procedure"],
            "methods": ["method", "methodology", "approach", "technique", "procedure"],
            "results": ["result", "finding", "outcome", "conclusion", "analysis"],
            "discussion": ["discussion", "implication", "interpretation", "significance"]
        }
        
        # Get keywords for the query type
        keywords = query_keywords.get(query_type.lower(), [query_type.lower()])
        
        # Find relevant chunks from sections matching query type
        candidate_chunks = []
        for sec_name in section_map:
            sec_name_lower = sec_name.lower()
            if any(keyword in sec_name_lower for keyword in keywords):
                candidate_chunks.extend(section_map[sec_name])
        
        # Fallback: if no specific sections found, search all sections
        if not candidate_chunks:
            candidate_chunks = [chunk for chunk_list in section_map.values() for chunk in chunk_list]
        
        if not candidate_chunks:
            return []

        # Extract texts and ensure we have proper metadata
        texts = []
        metadatas = []
        
        for c in candidate_chunks:
            if isinstance(c, dict) and 'body' in c:
                texts.append(c['body'])
                metadatas.append(c)
            elif isinstance(c, str):
                texts.append(c)
                metadatas.append({'section': 'Unknown', 'page': 'Unknown', 'body': c})

        if not texts:
            return []

        # Compute embeddings and similarities
        refs_emb = embedder.encode(texts)
        
        # Cosine similarity calculation with safety check
        query_norm = np.linalg.norm(query_emb)
        refs_norms = np.linalg.norm(refs_emb, axis=1)
        
        if query_norm == 0 or np.any(refs_norms == 0):
            return []
            
        sims = np.dot(refs_emb, query_emb) / (refs_norms * query_norm + 1e-8)
        
        # Get top_k matches
        idxs = np.argsort(sims)[::-1][:top_k]
        
        results = []
        for i in idxs:
            ref_chunk = metadatas[i]
            similarity_score = float(sims[i])
            
            # Only include results with reasonable similarity scores
            if similarity_score > 0.1:  # Threshold to filter very low similarities
                results.append({
                    "section": ref_chunk.get("section", "Unknown"),
                    "page": ref_chunk.get("page", "Unknown"),
                    "body": ref_chunk.get("body", texts[i]),
                    "similarity": similarity_score
                })
        
        return results
        
    except Exception as e:
        print(f"Error in cross_reference: {e}")
        return []

def build_section_map(sections):
    """
    Build section map from section chunks
    sections: list of dicts [{'section': ..., 'body': ..., 'page': ...}]
    Returns: {section_name: [chunk_dicts, ...]}
    """
    section_map = {}
    for chunk in sections:
        if not isinstance(chunk, dict) or 'section' not in chunk:
            continue
            
        sec_name = chunk['section']
        if sec_name not in section_map:
            section_map[sec_name] = []
        section_map[sec_name].append(chunk)
    
    return section_map

def get_related_sections(query, section_map, similarity_threshold=0.3):
    """
    Find sections most relevant to a query across all content
    Useful for broader context discovery
    """
    try:
        embedder = get_embedder()
        query_emb = embedder.encode(query)
        
        section_scores = {}
        
        for sec_name, chunks in section_map.items():
            if not chunks:
                continue
                
            # Combine all text from section
            combined_text = " ".join([
                chunk.get('body', '') for chunk in chunks if isinstance(chunk, dict)
            ])
            
            if len(combined_text.strip()) < 50:  # Skip very short sections
                continue
                
            sec_emb = embedder.encode(combined_text)
            similarity = np.dot(sec_emb, query_emb) / (
                np.linalg.norm(sec_emb) * np.linalg.norm(query_emb) + 1e-8
            )
            
            if similarity > similarity_threshold:
                section_scores[sec_name] = float(similarity)
        
        # Return sections sorted by relevance
        return sorted(section_scores.items(), key=lambda x: x[1], reverse=True)
        
    except Exception as e:
        print(f"Error in get_related_sections: {e}")
        return []

# Example usage and testing
if __name__ == "__main__":
    # Test with sample data
    sample_sections = [
        {"section": "Methods", "body": "We conducted experiments using...", "page": 3},
        {"section": "Results", "body": "The experimental results show...", "page": 5},
        {"section": "Discussion", "body": "These findings suggest...", "page": 7}
    ]
    
    section_map = build_section_map(sample_sections)
    user_question = "What experimental approach was used?"
    refs = cross_reference(user_question, rag_collection=None, section_map=section_map, 
                          query_type="experiment", top_k=2)
    
    for ref in refs:
        print(f"Section: {ref['section']} | Page: {ref['page']}")
        print(f"Excerpt: {ref['body'][:200]}...")
        print(f"Similarity: {ref['similarity']:.3f}\n---")
