from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional

from ..database import get_db
from ..auth import get_current_active_user
from .. import models, schemas
from .services import DocumentService
from .processor import DocumentProcessor

router = APIRouter(prefix="/api/documents", tags=["documents"])

document_service = DocumentService()
processor = DocumentProcessor()

@router.get("/")
async def list_documents(
    skip: int = 0,
    limit: int = 50,
    processed: Optional[bool] = None,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """List documents available to the user"""
    if current_user.role == schemas.UserRole.ADMIN:
        query = db.query(models.Document)
    else:
        # Students can only see processed documents
        query = db.query(models.Document).filter(models.Document.is_processed == True)
    
    if processed is not None:
        query = query.filter(models.Document.is_processed == processed)
    
    documents = query.order_by(models.Document.created_at.desc())\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = query.count()
    
    return {
        "documents": documents,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/{document_id}")
async def get_document(
    document_id: int,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get document details"""
    document = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    # Check permissions
    if current_user.role != schemas.UserRole.ADMIN and not document.is_processed:
        raise HTTPException(status_code=403, detail="Document not available")
    
    # Get questions from this document
    questions = db.query(models.Question)\
        .filter(models.Question.source_document_id == document_id)\
        .limit(20)\
        .all()
    
    # Get similar documents
    similar_documents = []
    if document.topics:
        # Find documents with similar topics
        similar = db.query(models.Document)\
            .filter(
                models.Document.id != document_id,
                models.Document.is_processed == True
            )\
            .filter(models.Document.topics.contains(document.topics[:2]))  # First 2 topics
        .limit(5)\
        .all()
        
        similar_documents = similar
    
    return {
        "document": document,
        "question_count": len(questions),
        "sample_questions": questions[:5],  # Show first 5 questions
        "similar_documents": similar_documents
    }

@router.get("/{document_id}/questions")
async def get_document_questions(
    document_id: int,
    skip: int = 0,
    limit: int = 20,
    difficulty: Optional[str] = None,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get questions from a specific document"""
    document = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    if current_user.role != schemas.UserRole.ADMIN and not document.is_processed:
        raise HTTPException(status_code=403, detail="Document not available")
    
    query = db.query(models.Question)\
        .filter(models.Question.source_document_id == document_id)
    
    if difficulty:
        query = query.filter(models.Question.difficulty == difficulty)
    
    questions = query.order_by(models.Question.id)\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = query.count()
    
    return {
        "document": {
            "id": document.id,
            "title": document.title,
            "filename": document.filename
        },
        "questions": questions,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/{document_id}/topics")
async def get_document_topics(
    document_id: int,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get topics from a document"""
    document = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    if current_user.role != schemas.UserRole.ADMIN and not document.is_processed:
        raise HTTPException(status_code=403, detail="Document not available")
    
    # Extract topics from document content if not already extracted
    if not document.topics and document.is_processed:
        # Try to extract from file
        try:
            text = ""
            if document.filepath.endswith('.pdf'):
                text = processor.extract_text_from_pdf(document.filepath)
            elif document.filepath.endswith('.txt'):
                text = processor.extract_text_from_txt(document.filepath)
            
            if text:
                topics = processor.extract_topics(text)
                document.topics = topics
                db.commit()
        except:
            pass
    
    # Also get topics from questions in this document
    question_topics = set()
    questions = db.query(models.Question)\
        .filter(models.Question.source_document_id == document_id)\
        .all()
    
    for q in questions:
        if q.topics:
            question_topics.update(q.topics)
    
    all_topics = list(set((document.topics or []) + list(question_topics)))
    
    return {
        "document_id": document_id,
        "document_title": document.title,
        "extracted_topics": document.topics or [],
        "question_topics": list(question_topics),
        "all_topics": all_topics
    }

@router.get("/topics/popular")
async def get_popular_topics(
    limit: int = 20,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get most popular topics across documents"""
    from sqlalchemy import func, text
    
    # Get topics from documents
    documents = db.query(models.Document)\
        .filter(models.Document.is_processed == True)\
        .all()
    
    topic_counts = {}
    for doc in documents:
        if doc.topics:
            for topic in doc.topics:
                topic_counts[topic] = topic_counts.get(topic, 0) + 1
    
    # Get topics from questions
    questions = db.query(models.Question).all()
    for q in questions:
        if q.topics:
            for topic in q.topics:
                topic_counts[topic] = topic_counts.get(topic, 0) + 1
    
    # Sort by frequency
    sorted_topics = sorted(topic_counts.items(), key=lambda x: x[1], reverse=True)
    
    return {
        "topics": [{"topic": t[0], "count": t[1]} for t in sorted_topics[:limit]],
        "total_unique_topics": len(topic_counts)
    }