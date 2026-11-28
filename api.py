import logging

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel
import requests

from rag.chain import answer_question
from rag.documents import save_and_load
from rag.store import add_documents

logger = logging.getLogger(__name__)

app = FastAPI(title="Developer Onboarding Assistant")


class Question(BaseModel):
    question: str


@app.get("/")
def home():
    return {"message": "Developer Onboarding Assistant API Running"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    try:
        docs = await save_and_load(file)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        logger.exception("Unexpected error loading file '%s'", file.filename)
        raise HTTPException(status_code=500, detail="Failed to process the uploaded file.") from error

    try:
        chunks = add_documents(docs)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except requests.HTTPError as error:
        logger.error("Embedding API error for '%s': %s", file.filename, error)
        raise HTTPException(status_code=502, detail="Embedding service error. Check your API key.") from error
    except Exception as error:
        logger.exception("Unexpected error indexing file '%s'", file.filename)
        raise HTTPException(status_code=500, detail="Failed to index the document.") from error

    return {"filename": file.filename, "chunks": chunks, "message": "indexed"}


@app.post("/ask")
def ask(request: Question):
    try:
        return answer_question(request.question)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except requests.HTTPError as error:
        logger.error("LLM API error: %s", error)
        raise HTTPException(status_code=502, detail="LLM service error. Check your API key.") from error
    except Exception as error:
        logger.exception("Unexpected error answering question")
        raise HTTPException(status_code=500, detail="Failed to generate an answer.") from error

