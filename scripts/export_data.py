#!/usr/bin/env python3
"""
Standalone script to export generation data for analytics/sales.
Can be run from command line or scheduled as a backup job.
"""

import sys
import os
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from lucidpie.data_export import export_all_data, get_upload_statistics
from lucidpie.database import DB_DIR


def main():
    """Export all data with options."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Export generation data for analytics/sales")
    parser.add_argument(
        "--anonymize",
        action="store_true",
        default=True,
        help="Anonymize user data (default: True)"
    )
    parser.add_argument(
        "--no-anonymize",
        dest="anonymize",
        action="store_false",
        help="Don't anonymize data (for internal use only)"
    )
    parser.add_argument(
        "--formats",
        nargs="+",
        choices=["json", "csv"],
        default=["json", "csv"],
        help="Export formats (default: json csv)"
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=None,
        help="Output directory (default: data/exports)"
    )
    parser.add_argument(
        "--stats-only",
        action="store_true",
        help="Only generate statistics, don't export full data"
    )
    
    args = parser.parse_args()
    
    # Determine output directory
    if args.output_dir:
        output_dir = Path(args.output_dir)
    else:
        output_dir = DB_DIR / "exports"
    
    output_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Exporting data...")
    print(f"  Anonymize: {args.anonymize}")
    print(f"  Formats: {args.formats}")
    print(f"  Output: {output_dir}")
    
    try:
        if args.stats_only:
            # Only generate statistics
            from lucidpie.database import load_generations
            from lucidpie.data_export import anonymize_generations, get_upload_statistics
            import json
            
            generations = load_generations()
            if args.anonymize:
                generations = anonymize_generations(generations)
            
            stats = get_upload_statistics(generations, anonymize=args.anonymize)
            
            stats_file = output_dir / f"{'anonymized_' if args.anonymize else ''}statistics.json"
            with open(stats_file, 'w', encoding='utf-8') as f:
                json.dump(stats, f, indent=2)
            
            print(f"✓ Statistics exported to: {stats_file}")
        else:
            # Export all data
            output_files = export_all_data(
                output_dir=output_dir,
                anonymize=args.anonymize,
                formats=args.formats
            )
            
            print(f"\n✓ Export complete!")
            for format_type, file_path in output_files.items():
                print(f"  {format_type}: {file_path}")
    
    except Exception as e:
        print(f"✗ Error: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()






