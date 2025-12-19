"""
Data export and anonymization utilities for analytics and data sales.
"""

import json
import csv
from pathlib import Path
from typing import Dict, List, Optional
from datetime import datetime
from collections import defaultdict
import hashlib
import sys

from lucidpie.database import load_generations, DB_DIR
from lucidpie.auth import load_users


def anonymize_user_id(user_id: str) -> str:
    """Anonymize user ID by hashing it."""
    return hashlib.sha256(user_id.encode()).hexdigest()[:16]


def anonymize_generations(generations: Dict) -> Dict:
    """
    Anonymize generation data by removing PII and hashing user IDs.
    
    Returns anonymized data suitable for analytics/sales.
    """
    anonymized = {}
    
    for user_id, user_generations in generations.items():
        # Hash user ID for anonymization
        anonymized_user_id = anonymize_user_id(user_id)
        
        anonymized[anonymized_user_id] = []
        
        for gen in user_generations:
            # Create anonymized generation record
            anonymized_gen = {
                "generation_id": gen.get("generation_id"),
                "user_id": anonymized_user_id,  # Anonymized
                "title": gen.get("title", "Cheatsheet"),
                "file_count": gen.get("file_count", 0),
                "file_metadata": [],  # Will anonymize file metadata
                "max_pages": gen.get("max_pages", 1),
                "is_optimal": gen.get("is_optimal", False),
                "created_at": gen.get("created_at"),
                "status": gen.get("status", "completed")
            }
            
            # Anonymize file metadata (keep useful analytics data, remove PII)
            if gen.get("file_metadata"):
                for file_meta in gen["file_metadata"]:
                    anonymized_file_meta = {
                        "filename": file_meta.get("filename", "unknown"),
                        "file_size": file_meta.get("file_size", 0),
                        "file_type": file_meta.get("file_type", ""),
                        "content_type": file_meta.get("content_type"),
                        "uploaded_at": file_meta.get("uploaded_at")
                        # Removed: file_path (contains session_id which could be traced)
                    }
                    anonymized_gen["file_metadata"].append(anonymized_file_meta)
            
            anonymized[anonymized_user_id].append(anonymized_gen)
    
    return anonymized


def export_to_csv(generations: Dict, output_path: Path) -> None:
    """Export generations data to CSV format."""
    rows = []
    
    for user_id, user_generations in generations.items():
        for gen in user_generations:
            # Base row data
            row = {
                "user_id": user_id,
                "generation_id": gen.get("generation_id", ""),
                "title": gen.get("title", "Cheatsheet"),
                "file_count": gen.get("file_count", 0),
                "max_pages": gen.get("max_pages", 1),
                "is_optimal": gen.get("is_optimal", False),
                "created_at": gen.get("created_at", ""),
                "status": gen.get("status", "completed")
            }
            
            # Add file metadata as separate columns
            if gen.get("file_metadata"):
                for i, file_meta in enumerate(gen["file_metadata"]):
                    row[f"file_{i+1}_name"] = file_meta.get("filename", "")
                    row[f"file_{i+1}_size"] = file_meta.get("file_size", 0)
                    row[f"file_{i+1}_type"] = file_meta.get("file_type", "")
                    row[f"file_{i+1}_content_type"] = file_meta.get("content_type", "")
                    row[f"file_{i+1}_uploaded_at"] = file_meta.get("uploaded_at", "")
            else:
                # Fill in empty columns if no metadata
                for i in range(10):  # Support up to 10 files
                    row[f"file_{i+1}_name"] = ""
                    row[f"file_{i+1}_size"] = 0
                    row[f"file_{i+1}_type"] = ""
                    row[f"file_{i+1}_content_type"] = ""
                    row[f"file_{i+1}_uploaded_at"] = ""
            
            rows.append(row)
    
    if not rows:
        return
    
    # Get all unique column names
    all_columns = set()
    for row in rows:
        all_columns.update(row.keys())
    
    # Write CSV
    with open(output_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=sorted(all_columns))
        writer.writeheader()
        writer.writerows(rows)


def get_upload_statistics(generations: Dict, anonymize: bool = True) -> Dict:
    """
    Generate aggregated statistics about uploads.
    
    Returns anonymized statistics suitable for market research.
    """
    stats = {
        "total_generations": 0,
        "total_files": 0,
        "total_file_size": 0,
        "file_types": defaultdict(int),
        "file_size_distribution": {
            "small": 0,  # < 1MB
            "medium": 0,  # 1-10MB
            "large": 0   # > 10MB
        },
        "generations_by_month": defaultdict(int),
        "average_files_per_generation": 0,
        "average_file_size": 0,
        "optimal_vs_manual": {
            "optimal": 0,
            "manual": 0
        },
        "page_count_distribution": defaultdict(int)
    }
    
    for user_id, user_generations in generations.items():
        stats["total_generations"] += len(user_generations)
        
        for gen in user_generations:
            # Count optimal vs manual
            if gen.get("is_optimal", False):
                stats["optimal_vs_manual"]["optimal"] += 1
            else:
                stats["optimal_vs_manual"]["manual"] += 1
            
            # Page count distribution
            max_pages = gen.get("max_pages", 1)
            stats["page_count_distribution"][max_pages] += 1
            
            # Date statistics
            created_at = gen.get("created_at", "")
            if created_at:
                try:
                    dt = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                    month_key = f"{dt.year}-{dt.month:02d}"
                    stats["generations_by_month"][month_key] += 1
                except:
                    pass
            
            # File metadata statistics
            if gen.get("file_metadata"):
                stats["total_files"] += len(gen["file_metadata"])
                
                for file_meta in gen["file_metadata"]:
                    file_size = file_meta.get("file_size", 0)
                    stats["total_file_size"] += file_size
                    
                    # File size distribution
                    if file_size < 1024 * 1024:  # < 1MB
                        stats["file_size_distribution"]["small"] += 1
                    elif file_size < 10 * 1024 * 1024:  # < 10MB
                        stats["file_size_distribution"]["medium"] += 1
                    else:
                        stats["file_size_distribution"]["large"] += 1
                    
                    # File type distribution
                    file_type = file_meta.get("file_type", "").lower()
                    if file_type:
                        stats["file_types"][file_type] += 1
    
    # Calculate averages
    if stats["total_generations"] > 0:
        stats["average_files_per_generation"] = stats["total_files"] / stats["total_generations"]
    
    if stats["total_files"] > 0:
        stats["average_file_size"] = stats["total_file_size"] / stats["total_files"]
    
    # Convert defaultdicts to regular dicts for JSON serialization
    stats["file_types"] = dict(stats["file_types"])
    stats["generations_by_month"] = dict(stats["generations_by_month"])
    stats["page_count_distribution"] = dict(stats["page_count_distribution"])
    
    return stats


def export_all_data(
    output_dir: Path,
    anonymize: bool = True,
    formats: List[str] = ["json", "csv"]
) -> Dict[str, Path]:
    """
    Export all generation data in multiple formats.
    
    Returns dict mapping format to output file path.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Load data
    generations = load_generations()
    
    # Anonymize if requested
    if anonymize:
        generations = anonymize_generations(generations)
        prefix = "anonymized"
    else:
        prefix = "full"
    
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    output_files = {}
    
    # Export JSON
    if "json" in formats:
        json_path = output_dir / f"{prefix}_generations_{timestamp}.json"
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(generations, f, indent=2)
        output_files["json"] = json_path
    
    # Export CSV
    if "csv" in formats:
        csv_path = output_dir / f"{prefix}_generations_{timestamp}.csv"
        export_to_csv(generations, csv_path)
        output_files["csv"] = csv_path
    
    # Export statistics
    stats = get_upload_statistics(generations, anonymize=anonymize)
    stats_path = output_dir / f"{prefix}_statistics_{timestamp}.json"
    with open(stats_path, 'w', encoding='utf-8') as f:
        json.dump(stats, f, indent=2)
    output_files["statistics"] = stats_path
    
    return output_files

