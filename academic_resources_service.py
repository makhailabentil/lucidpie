"""
Academic Resources Service - Legal OER (Open Educational Resources) access.
Integrates Internet Archive, Google Books API, and OpenStax for maximum legal coverage.
All sources are copyright-compliant and legally accessible.
"""

import os
import httpx
from typing import List, Dict, Optional
import json
from urllib.parse import quote

# Google Books API (free, no key required for basic usage)
GOOGLE_BOOKS_API = "https://www.googleapis.com/books/v1/volumes"

# Internet Archive API
INTERNET_ARCHIVE_API = "https://archive.org/services/search/v1/scrape"


class InternetArchiveService:
    """Service for accessing Internet Archive / Open Library books."""
    
    def __init__(self):
        self.base_url = "https://archive.org"
        self.search_url = "https://archive.org/advancedsearch.php"
    
    def search(self, query: str, max_results: int = 10) -> List[Dict]:
        """
        Search Internet Archive for books.
        
        Args:
            query: Search query (title, author, subject)
            max_results: Maximum number of results
            
        Returns:
            List of book dictionaries
        """
        try:
            # Use Internet Archive search API
            with httpx.Client(timeout=15.0) as client:
                # Use the scrape API endpoint
                scrape_url = f"{INTERNET_ARCHIVE_API}?q={quote(query)}&count={max_results}&fields=identifier,title,creator,date,subject,downloads"
                response = client.get(scrape_url, timeout=15.0)
                
                if response.status_code == 200:
                    data = response.json()
                    items = data.get("items", [])
                    return self._format_archive_results(items[:max_results])
                else:
                    # Fallback: return empty list if API fails
                    print(f"Internet Archive API returned status {response.status_code}")
                    return []
        except Exception as e:
            print(f"Error searching Internet Archive: {e}")
            # Return empty list on error - don't break the whole flow
            return []
    
    def _format_archive_results(self, items: List[Dict]) -> List[Dict]:
        """Format Internet Archive results."""
        formatted = []
        for item in items:
            formatted.append({
                "id": item.get("identifier") or item.get("id", ""),
                "title": item.get("title") or item.get("name", "Unknown Title"),
                "author": ", ".join(item.get("creator", [])) if isinstance(item.get("creator"), list) else item.get("creator", "Unknown Author"),
                "year": item.get("date") or item.get("year", ""),
                "subject": item.get("subject", []),
                "source": "internet_archive",
                "access_type": "borrow",  # Internet Archive uses borrowing
                "url": f"https://archive.org/details/{item.get('identifier', '')}",
                "downloads": item.get("downloads", 0)
            })
        return formatted
    
    def get_book_metadata(self, identifier: str) -> Optional[Dict]:
        """Get detailed metadata for a book by identifier."""
        try:
            metadata_url = f"https://archive.org/metadata/{identifier}"
            with httpx.Client(timeout=10.0) as client:
                response = client.get(metadata_url)
                if response.status_code == 200:
                    return response.json()
            return None
        except Exception as e:
            print(f"Error getting book metadata: {e}")
            return None


class GoogleBooksService:
    """Service for accessing Google Books API (metadata and previews)."""
    
    def __init__(self):
        self.api_url = GOOGLE_BOOKS_API
    
    def search(self, query: str, max_results: int = 10, filter_type: str = "books") -> List[Dict]:
        """
        Search Google Books API.
        
        Args:
            query: Search query
            max_results: Maximum results
            filter_type: "books", "ebooks", or "free-ebooks"
            
        Returns:
            List of book dictionaries
        """
        try:
            params = {
                "q": query,
                "maxResults": max_results,
                "filter": filter_type,
                "orderBy": "relevance"
            }
            
            with httpx.Client(timeout=10.0) as client:
                response = client.get(self.api_url, params=params)
                if response.status_code == 200:
                    data = response.json()
                    items = data.get("items", [])
                    return self._format_google_results(items)
            
            return []
        except Exception as e:
            print(f"Error searching Google Books: {e}")
            return []
    
    def _format_google_results(self, items: List[Dict]) -> List[Dict]:
        """Format Google Books API results."""
        formatted = []
        for item in items:
            volume_info = item.get("volumeInfo", {})
            access_info = item.get("accessInfo", {})
            
            # Determine access type
            access_type = "preview"
            if access_info.get("accessViewStatus") == "FULL_PUBLIC_DOMAIN":
                access_type = "full"
            elif access_info.get("epub", {}).get("isAvailable"):
                access_type = "purchase"
            
            formatted.append({
                "id": item.get("id", ""),
                "title": volume_info.get("title", "Unknown Title"),
                "author": ", ".join(volume_info.get("authors", [])) or "Unknown Author",
                "year": volume_info.get("publishedDate", ""),
                "subject": volume_info.get("categories", []),
                "description": volume_info.get("description", ""),
                "isbn": volume_info.get("industryIdentifiers", [{}])[0].get("identifier", "") if volume_info.get("industryIdentifiers") else "",
                "page_count": volume_info.get("pageCount", 0),
                "source": "google_books",
                "access_type": access_type,
                "preview_url": volume_info.get("previewLink", ""),
                "info_url": volume_info.get("infoLink", ""),
                "thumbnail": volume_info.get("imageLinks", {}).get("thumbnail", "") if volume_info.get("imageLinks") else ""
            })
        
        return formatted


class OpenStaxService:
    """Service for accessing OpenStax free textbooks."""
    
    def __init__(self):
        self.base_url = "https://openstax.org"
        # OpenStax books list (can be scraped or hardcoded)
        self.books = [
            {"title": "College Physics", "subject": "Physics", "url": "https://openstax.org/details/books/college-physics"},
            {"title": "College Algebra", "subject": "Mathematics", "url": "https://openstax.org/details/books/college-algebra"},
            {"title": "Biology", "subject": "Biology", "url": "https://openstax.org/details/books/biology"},
            {"title": "Chemistry", "subject": "Chemistry", "url": "https://openstax.org/details/books/chemistry"},
            {"title": "Calculus Volume 1", "subject": "Mathematics", "url": "https://openstax.org/details/books/calculus-volume-1"},
            {"title": "Calculus Volume 2", "subject": "Mathematics", "url": "https://openstax.org/details/books/calculus-volume-2"},
            {"title": "Calculus Volume 3", "subject": "Mathematics", "url": "https://openstax.org/details/books/calculus-volume-3"},
            {"title": "Statistics", "subject": "Statistics", "url": "https://openstax.org/details/books/statistics"},
            {"title": "Introduction to Sociology", "subject": "Sociology", "url": "https://openstax.org/details/books/introduction-sociology"},
            {"title": "Principles of Economics", "subject": "Economics", "url": "https://openstax.org/details/books/principles-economics"},
            # Add more as needed
        ]
    
    def search(self, query: str, max_results: int = 10) -> List[Dict]:
        """Search OpenStax textbooks."""
        query_lower = query.lower()
        results = []
        
        for book in self.books:
            if (query_lower in book["title"].lower() or 
                query_lower in book["subject"].lower()):
                results.append({
                    "id": book["url"].split("/")[-1],
                    "title": book["title"],
                    "author": "OpenStax",
                    "subject": book["subject"],
                    "source": "openstax",
                    "access_type": "free",
                    "url": book["url"],
                    "year": "2024"
                })
        
        return results[:max_results]
    
    def search_by_subject(self, subject: str) -> List[Dict]:
        """Search OpenStax by subject."""
        subject_lower = subject.lower()
        results = []
        
        for book in self.books:
            if subject_lower in book["subject"].lower():
                results.append({
                    "id": book["url"].split("/")[-1],
                    "title": book["title"],
                    "author": "OpenStax",
                    "subject": book["subject"],
                    "source": "openstax",
                    "access_type": "free",
                    "url": book["url"],
                    "year": "2024"
                })
        
        return results


class AcademicResourcesService:
    """
    Main service combining multiple legal sources for maximum academic coverage.
    Free to use - no API keys required for basic functionality.
    """
    
    def __init__(self):
        self.internet_archive = InternetArchiveService()
        self.google_books = GoogleBooksService()
        self.openstax = OpenStaxService()
    
    def search_all_sources(self, query: str, subject: str = None, max_results: int = 20) -> Dict:
        """
        Search across all legal sources for maximum coverage.
        
        Args:
            query: Search query
            subject: Optional subject/course code
            max_results: Maximum results per source
            
        Returns:
            Dictionary with results from each source
        """
        results = {
            "internet_archive": [],
            "google_books": [],
            "openstax": []
        }
        
        # Search Internet Archive (20M+ titles, full text available)
        try:
            results["internet_archive"] = self.internet_archive.search(query, max_results=max_results)
        except Exception as e:
            print(f"Error searching Internet Archive: {e}")
        
        # Search Google Books (metadata + previews)
        try:
            results["google_books"] = self.google_books.search(query, max_results=max_results)
        except Exception as e:
            print(f"Error searching Google Books: {e}")
        
        # Search OpenStax (modern free textbooks)
        try:
            if subject:
                results["openstax"] = self.openstax.search_by_subject(subject)
            else:
                results["openstax"] = self.openstax.search(query, max_results=5)
        except Exception as e:
            print(f"Error searching OpenStax: {e}")
        
        return results
    
    def get_best_matches(self, query: str, subject: str = None, max_results: int = 10) -> List[Dict]:
        """
        Get best matches across all sources, prioritizing full-text access.
        
        Args:
            query: Search query
            subject: Optional subject/course code
            max_results: Total number of results to return
            
        Returns:
            List of best matching books, prioritized by access type
        """
        all_results = self.search_all_sources(query, subject, max_results=20)
        
        prioritized = []
        
        # 1. OpenStax first (free, modern, high-quality textbooks)
        prioritized.extend(all_results["openstax"][:3])
        
        # 2. Internet Archive (full text available via borrowing)
        prioritized.extend(all_results["internet_archive"][:5])
        
        # 3. Google Books (metadata + previews, helps with discovery)
        prioritized.extend(all_results["google_books"][:5])
        
        # Remove duplicates based on title similarity
        unique_results = self._remove_duplicates(prioritized)
        
        return unique_results[:max_results]
    
    def _remove_duplicates(self, books: List[Dict]) -> List[Dict]:
        """Remove duplicate books based on title similarity."""
        seen_titles = set()
        unique = []
        
        for book in books:
            title_lower = book.get("title", "").lower()
            # Simple deduplication - can be enhanced
            if title_lower not in seen_titles:
                seen_titles.add(title_lower)
                unique.append(book)
        
        return unique
    
    def find_relevant_books(self, topic: str, course_code: str = None) -> List[Dict]:
        """
        Find relevant textbooks for a given topic/course.
        Smart search combining multiple queries.
        
        Args:
            topic: Subject or topic name
            course_code: Optional course code (e.g., "CS101", "PHYS 201")
            
        Returns:
            List of relevant books
        """
        # Build search queries
        queries = [topic]
        if course_code:
            queries.append(course_code)
            # Extract subject from course code if possible
            if len(course_code) >= 2:
                subject_code = course_code[:4].strip()
                queries.append(subject_code)
        
        all_results = []
        for query in queries:
            results = self.get_best_matches(query, subject=topic, max_results=5)
            all_results.extend(results)
        
        # Remove duplicates and return top results
        unique = self._remove_duplicates(all_results)
        return unique[:10]

