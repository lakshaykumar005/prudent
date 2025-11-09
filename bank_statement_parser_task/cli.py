#!/usr/bin/env python3
import sys
import json
import argparse
from pathlib import Path
from process_bank_statement import process_bank_statement

def main():
    parser = argparse.ArgumentParser(description="Parse bank statements and extract structured data using Gemini AI", formatter_class=argparse.RawDescriptionHelpFormatter, epilog="""Examples:
  python cli.py statement.pdf
  python cli.py statement.png --test-mode
  python cli.py statement.pdf > output.json""")
    parser.add_argument("file_path", type=str, help="Path to bank statement file (PDF or image)")
    parser.add_argument("--test-mode", action="store_true", help="Use mock data and skip API calls (for testing)")
    parser.add_argument("--output", "-o", type=str, help="Output file path (default: stdout)")
    args = parser.parse_args()
    if not args.test_mode:
        file_path_obj = Path(args.file_path)
        if not file_path_obj.exists():
            print(f"Error: File not found: {args.file_path}", file=sys.stderr)
            sys.exit(1)
    try:
        result = process_bank_statement(args.file_path, test_mode=args.test_mode)
        output_json = json.dumps(result, indent=2, ensure_ascii=False)
        if args.output:
            output_path = Path(args.output)
            output_path.write_text(output_json, encoding="utf-8")
            print(f"Output written to: {args.output}", file=sys.stderr)
        else:
            print(output_json)
        sys.exit(0)
    except ValueError as e:
        print(f"Error: {str(e)}", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError as e:
        print(f"Error: {str(e)}", file=sys.stderr)
        sys.exit(1)
    except RuntimeError as e:
        print(f"Error: {str(e)}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {str(e)}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
