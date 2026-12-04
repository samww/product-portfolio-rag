"""Evals: uv run python scripts/eval.py [ID ...] [--update-baseline]"""
import os, sys
from pathlib import Path
import chromadb
from dotenv import load_dotenv
from openai import OpenAI

sys.path.insert(0, str(Path(__file__).parent.parent))
from src.evals.cli import main
from src.evals.runner import Pipeline
from src.rag.embeddings import build_embed


def build_pipeline() -> Pipeline:
    load_dotenv()
    openai_client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=60)
    collection = chromadb.PersistentClient(path=".chroma").get_or_create_collection("portfolio")
    return Pipeline(collection, build_embed(openai_client), openai_client)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # answers can contain arrows the Windows console can't
    sys.exit(main(sys.argv[1:], build_pipeline))
