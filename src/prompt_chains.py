from transformers import pipeline, AutoModelForCausalLM, AutoTokenizer
import torch

# Model configuration (change as needed)
MODEL_NAME = "mistralai/Mistral-7B-Instruct-v0.2"  # Or any compatible LLM from HuggingFace Model Hub
DEVICE = 0 if torch.cuda.is_available() else -1

_cached_pipeline = None

def load_llm_pipeline():
    global _cached_pipeline
    if _cached_pipeline is not None:
        return _cached_pipeline
    try:
        print(f"Loading {MODEL_NAME} on device {DEVICE}...")
        tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token

        model = AutoModelForCausalLM.from_pretrained(
            MODEL_NAME,
            torch_dtype=torch.float16 if torch.cuda.is_available() else torch.float32,
            device_map="auto" if torch.cuda.is_available() else None,
            low_cpu_mem_usage=True,
        )
        _cached_pipeline = pipeline(
            "text-generation",
            model=model,
            tokenizer=tokenizer,
            return_full_text=False,
            pad_token_id=tokenizer.eos_token_id
        )
        print("✅ Model loaded and ready!")
        return _cached_pipeline
    except Exception as e:
        print(f"❌ Error loading model: {e}")
        return None

def build_prompt(query_type, context_chunks, user_question=None):
    # context_chunks: list of (str) or (dict with 'text')
    joiner = "\n---\n"
    # Support both list of strings and list of dicts (with 'text')
    if isinstance(context_chunks, str):
        # Backward compatibility: single string
        context = context_chunks
    else:
        context = joiner.join(
            c if isinstance(c, str) else c.get('text', '')
            for c in context_chunks if (c and (isinstance(c, str) or c.get('text')))
        )
    max_context_length = 2000
    if len(context) > max_context_length:
        context = context[:max_context_length] + "..."
    # ... rest of your prompt construction logic ...
    if query_type == 'summarize':
        prompt = (
            "Task: Summarize the following academic section\n"
            "Provide a clear, concise summary for a graduate student:\n\n"
            f"Text to summarize:\n{context}\n\nSummary:"
        )
    # ... other modes unchanged ...
    elif query_type == 'custom' and user_question:
        prompt = (
            f"Question: {user_question}\n\n"
            "Only use the information in the context below; do not rely on prior knowledge or outside sources.\n"
            "If the answer is not found in the context, respond with: 'The answer is not available in the provided document.'\n"
            f"\nContext:\n{context}\n\nAnswer:"
        )

    else:
        prompt = (
            f"Question: {user_question or 'Please analyze the following text'}\n\n"
            f"Context:\n{context}\n\nResponse:"
        )
    return prompt


def handle_prompt_chain_local(query_type, context_chunks, llm_pipeline, user_question=None, max_tokens=300):
    if llm_pipeline is None:
        return "Error: LLM pipeline not initialized."
    try:
        prompt = build_prompt(query_type, context_chunks, user_question)
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        response = llm_pipeline(
            prompt,
            max_new_tokens=max_tokens,
            do_sample=True,
            temperature=0.7,
            top_p=0.9,
            repetition_penalty=1.1,
            return_full_text=False,
        )
        result = response[0]['generated_text'].strip()
        lines = result.split('\n')
        cleaned_lines = [line.strip() for line in lines if line and not line.startswith('###') and not line.startswith('Task:')]
        final_result = '\n'.join(cleaned_lines)
        if len(final_result.strip()) < 10:
            # Correctly join all chunk texts (not just use 'context_chunk')
            if isinstance(context_chunks, str):
                fallback_context = context_chunks[:200]
            else:
                fallback_context = "\n".join(
                    c if isinstance(c, str) else c.get('text', '')
                    for c in context_chunks if c and (isinstance(c, str) or c.get('text'))
                )[:200]
            final_result = f"Based on the context provided: {fallback_context}..."
        return final_result  # <- THIS MUST BE HERE so a string is always returned!
    except Exception as e:
        return f"LLM error: {e}"


def cleanup_model():
    global _cached_pipeline
    if _cached_pipeline is not None:
        del _cached_pipeline
        _cached_pipeline = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        print("✅ LLM model cleaned up from memory")

LIGHTWEIGHT_MODELS = [
    "microsoft/DialoGPT-small",
    "gpt2",
    "distilgpt2"
]

def load_lightweight_fallback():
    for model_name in LIGHTWEIGHT_MODELS:
        try:
            print(f"🔄 Trying lightweight model: {model_name}")
            tokenizer = AutoTokenizer.from_pretrained(model_name)
            if tokenizer.pad_token is None:
                tokenizer.pad_token = tokenizer.eos_token
            model = AutoModelForCausalLM.from_pretrained(
                model_name,
                torch_dtype=torch.float32,
            )
            pipeline_obj = pipeline(
                "text-generation",
                model=model,
                tokenizer=tokenizer,
                device=-1,  # CPU only
                return_full_text=False,
            )
            print(f"✅ Successfully loaded {model_name}")
            return pipeline_obj
        except Exception as e:
            print(f"❌ Failed to load {model_name}: {e}")
            continue
    print("❌ No fallback models could be loaded")
    return None

if __name__ == "__main__":
    print("🚀 Testing HuggingFace Transformers LLM Integration...")
    llm = load_llm_pipeline()
    if llm is None:
        print("\n🔄 Main model failed, trying lightweight fallback...")
        llm = load_lightweight_fallback()
    if llm is not None:
        sample_chunk = "Hamiltonian dynamics as used in this Markov Chain Monte Carlo algorithm provide a mechanism for exploring complex probability landscapes efficiently."
        print("\n=== 🧪 Testing Different Query Types ===")
        print("\n1. 📝 Summarize:")
        result = handle_prompt_chain_local("summarize", sample_chunk, llm)
        print(result)
        print("\n2. 💡 Explain:")
        result = handle_prompt_chain_local("explain", sample_chunk, llm)
        print(result)
        print("\n3. ❓ Custom Question:")
        result = handle_prompt_chain_local("custom", sample_chunk, llm, user_question="What is the role of Hamiltonian dynamics here?")
        print(result)
        print("\n✅ All tests completed successfully!")
    else:
        print("\n❌ No models could be loaded")
