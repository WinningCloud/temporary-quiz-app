import os
import shutil
from pathlib import Path
from typing import List, Optional
from fastapi import UploadFile
from sqlalchemy.orm import Session

from .. import models
from config import settings

class DocumentService:
    """Service for document management"""
    
    def __init__(self):
        self.upload_dir = Path(settings.UPLOAD_FOLDER)
        self.upload_dir.mkdir(exist_ok=True)
    
    def save_uploaded_file(self, file: UploadFile, user_id: int) -> str:
        """Save uploaded file and return filepath"""
        # Generate unique filename
        unique_filename = f"{user_id}_{os.urandom(4).hex()}_{file.filename}"
        filepath = self.upload_dir / unique_filename
        
        # Save file
        with open(filepath, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        return str(filepath)
    
    def get_file_info(self, filepath: str) -> dict:
        """Get file information"""
        path = Path(filepath)
        
        if not path.exists():
            raise FileNotFoundError(f"File not found: {filepath}")
        
        return {
            "filename": path.name,
            "file_size": path.stat().st_size,
            "created_at": path.stat().st_ctime,
            "modified_at": path.stat().st_mtime
        }
    
    def delete_file(self, filepath: str):
        """Delete file from disk"""
        path = Path(filepath)
        if path.exists():
            path.unlink()
    
    def get_document_stats(self, db: Session) -> dict:
        """Get document statistics"""
        total = db.query(models.Document).count()
        processed = db.query(models.Document).filter(models.Document.is_processed == True).count()
        pending = db.query(models.Document).filter(models.Document.processing_status == "pending").count()
        processing = db.query(models.Document).filter(models.Document.processing_status == "processing").count()
        failed = db.query(models.Document).filter(models.Document.processing_status == "failed").count()
        
        # Get file size distribution
        sizes = db.query(models.Document.file_size).filter(models.Document.file_size.isnot(None)).all()
        total_size = sum([s[0] for s in sizes]) if sizes else 0
        
        return {
            "total_documents": total,
            "processed_documents": processed,
            "pending_documents": pending,
            "processing_documents": processing,
            "failed_documents": failed,
            "total_size_mb": round(total_size / (1024 * 1024), 2),
            "average_size_mb": round((total_size / total) / (1024 * 1024), 2) if total > 0 else 0
        }