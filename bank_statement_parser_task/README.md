*Bank Statement Parser*

A Python tool that extracts structured data from bank statements using Google Gemini AI. It works with PDF files and images.

## Setup & Installation

You need Python 3.9 or higher and a Gemini API key.

1. Install dependencies:
pip install -r requirements.txt

2. Create a `.env` file in the project folder and add your API key:
GEMINI_API_KEY=your-api-key-here

**How to Run process_bank_statement(file_path)**

**Single file:**
python3 process_bank_statement.py <filename>

Example:
python3 process_bank_statement.py statement.pdf
python3 process_bank_statement.py statement.png
If the file is in a different location:
python3 process_bank_statement.py /path/to/your/statement.pdf
Or using relative path:
python3 process_bank_statement.py ../documents/statement.pdf

**Test Mode Usage**
Add the `--test-mode` flag to use mock data. Test mode:
- Uses mock data instead of real API calls
- Skips all external API calls (no API key needed)
- Masks sensitive information (account numbers)

Usage:
python3 process_bank_statement.py <filename> --test-mode

You can also use it as a Python module:
python
from process_bank_statement import process_bank_statement
result = process_bank_statement("filename.pdf", test_mode=True)

The function returns a dictionary with `fields`, `insights`, and `quality` keys. Output is JSON format.

**Known Limitations**
- API rate limits apply. Each file makes multiple API calls (one per page for PDFs).
- Large PDFs take time to process since each page needs a separate API call.
- Very blurry or heavily rotated images may not extract well.
- Works best with English bank statements.
- Non-standard statement formats might not parse correctly.
- If a statement has multiple accounts, only the first one is extracted.
- Ambiguous dates might be interpreted incorrectly.
- Small balance discrepancies due to rounding may trigger warnings.
- Each file processed uses Gemini API credits.
