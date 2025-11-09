#!/usr/bin/env python3
import os
import sys
import json
import re
import warnings
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import time

os.environ["PYTHONWARNINGS"] = "ignore"
warnings.filterwarnings("ignore")
warnings.simplefilter("ignore", FutureWarning)
warnings.simplefilter("ignore", UserWarning)

from io import StringIO
import contextlib

@contextlib.contextmanager
def suppress_output():
    with open(os.devnull, 'w') as devnull:
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        try:
            sys.stdout = devnull
            sys.stderr = devnull
            yield
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

with suppress_output():
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass
    
    try:
        import google.generativeai as genai
        from PIL import Image
    except ImportError:
        genai = None
        Image = None

if genai is None or Image is None:
    print("Warning: Required packages not installed. Install with: pip install -r requirements.txt", file=sys.stderr)

MOCK_STATEMENT_TEXT = """
BANK STATEMENT
HDFC Bank
Account Holder: John Doe
Account Number: 1234567890123456
Account Type: Savings
Statement Period: October 2024

Opening Balance: ₹50,000.00
Closing Balance: ₹75,500.00

TRANSACTIONS:
Date: 2024-10-01 | Description: SALARY CREDIT | Amount: +₹50,000.00 | Balance: ₹1,00,000.00
Date: 2024-10-05 | Description: ATM WITHDRAWAL - HDFC ATM Mumbai | Amount: -₹5,000.00 | Balance: ₹95,000.00
Date: 2024-10-10 | Description: UPI PAYMENT - Amazon | Amount: -₹2,500.00 | Balance: ₹92,500.00
Date: 2024-10-15 | Description: TRANSFER TO SAVINGS | Amount: -₹20,000.00 | Balance: ₹72,500.00
Date: 2024-10-20 | Description: INTEREST CREDIT | Amount: +₹500.00 | Balance: ₹73,000.00
Date: 2024-10-25 | Description: UPI PAYMENT - Grocery Store | Amount: -₹1,500.00 | Balance: ₹71,500.00
Date: 2024-10-30 | Description: BONUS CREDIT | Amount: +₹4,000.00 | Balance: ₹75,500.00

Total Credits: ₹54,500.00
Total Debits: ₹29,000.00
Average Daily Balance: ₹85,000.00
Overdraft Count: 0
NSF Count: 0
"""

def load_gemini_api_key() -> str:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY environment variable not set. Please set it before running the parser.")
    return api_key

def initialize_gemini(api_key: str):
    if genai is None:
        raise ImportError("google-generativeai package not installed")
    genai.configure(api_key=api_key)

def load_prompt_file(filename: str) -> str:
    prompt_path = Path(__file__).parent / filename
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt file not found: {filename}")
    return prompt_path.read_text(encoding="utf-8")

def extract_text_from_image(image_path: str) -> Tuple[str, List[str]]:
    if Image is None:
        raise ImportError("Pillow package not installed")
    image = Image.open(image_path)
    rotation_warnings = []
    
    width, height = image.size
    if width < height:
        rotation_warnings.append("Image appears to be in portrait orientation - may need rotation")
    
    model = genai.GenerativeModel('gemini-2.5-flash')
    try:
        response = model.generate_content(
            ["Extract all text from this bank statement image. Return only the raw text content, preserving the structure and formatting as much as possible. Note if the image appears rotated or blurred.", image],
            generation_config={"temperature": 0.1, "max_output_tokens": 8192}
        )
        text = response.text
        if "rotated" in text.lower() or "rotation" in text.lower():
            rotation_warnings.append("Image rotation detected during OCR extraction")
        return text, rotation_warnings
    except Exception as e:
        raise RuntimeError(f"Failed to extract text from image: {str(e)}")

def extract_text_from_pdf(pdf_path: str) -> Tuple[str, List[str]]:
    try:
        import fitz
    except ImportError:
        raise ImportError("PyMuPDF package not installed. Install with: pip install PyMuPDF")
    doc = fitz.open(pdf_path)
    model = genai.GenerativeModel('gemini-2.5-flash')
    all_text = []
    rotation_warnings = []
    for page_num in range(len(doc)):
        page = doc[page_num]
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        img_data = pix.tobytes("png")
        from io import BytesIO
        img = Image.open(BytesIO(img_data))
        width, height = img.size
        if width < height:
            rotation_warnings.append(f"Page {page_num + 1} appears to be in portrait orientation")
        try:
            response = model.generate_content(
                [f"Extract all text from page {page_num + 1} of this bank statement PDF. Return only the raw text content, preserving the structure and formatting as much as possible. Note if the page appears rotated or blurred.", img],
                generation_config={"temperature": 0.1, "max_output_tokens": 8192}
            )
            page_text = response.text
            all_text.append(page_text)
            if "rotated" in page_text.lower() or "rotation" in page_text.lower():
                rotation_warnings.append(f"Page {page_num + 1} rotation detected during OCR extraction")
        except Exception as e:
            raise RuntimeError(f"Failed to extract text from PDF page {page_num + 1}: {str(e)}")
    doc.close()
    return "\n\n".join(all_text), rotation_warnings

def call_gemini_with_retry(prompt: str, max_retries: int = 1, timeout: int = 30, model_name: str = "gemini-2.5-flash") -> str:
    model = genai.GenerativeModel(model_name)
    for attempt in range(max_retries + 1):
        try:
            start_time = time.time()
            response = model.generate_content(prompt, generation_config={"temperature": 0.1, "max_output_tokens": 8192})
            elapsed = time.time() - start_time
            if elapsed > timeout:
                raise TimeoutError(f"Gemini API call exceeded {timeout}s timeout")
            return response.text
        except Exception as e:
            if attempt < max_retries:
                wait_time = 2 ** attempt
                time.sleep(wait_time)
                continue
            else:
                raise RuntimeError(f"Gemini API call failed after {max_retries + 1} attempts: {str(e)}")

def extract_json_from_response(response_text: str) -> Dict[str, Any]:
    json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', response_text, re.DOTALL)
    if json_match:
        json_str = json_match.group(1)
    else:
        json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
        if json_match:
            json_str = json_match.group(0)
        else:
            raise ValueError("No JSON found in Gemini response")
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        raise ValueError(f"Failed to parse JSON from response: {str(e)}")

def normalize_date(date_str: Any) -> Optional[str]:
    if not date_str or date_str == "":
        return None
    date_str = str(date_str).strip()
    formats = ["%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%d.%m.%Y", "%d %B %Y", "%d %b %Y"]
    for fmt in formats:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    return date_str

def normalize_number(num_str: Any) -> Optional[float]:
    if num_str is None or num_str == "":
        return None
    if isinstance(num_str, (int, float)):
        return float(num_str)
    num_str = str(num_str).strip()
    num_str = re.sub(r'[₹$€,£]', '', num_str)
    num_str = re.sub(r',', '', num_str)
    try:
        return float(num_str)
    except ValueError:
        return None

def mask_account_number(account_num: Any) -> str:
    if not account_num:
        return ""
    account_str = str(account_num).strip()
    if len(account_str) <= 4:
        return account_str
    return "****" + account_str[-4:]

def validate_balance_consistency(fields: Dict[str, Any]) -> List[str]:
    warnings = []
    summary = fields.get("summary_values", {})
    opening = normalize_number(summary.get("opening_balance"))
    closing = normalize_number(summary.get("closing_balance"))
    total_credits = normalize_number(summary.get("total_credits", 0))
    total_debits = normalize_number(summary.get("total_debits", 0))
    if opening is not None and closing is not None and total_credits is not None and total_debits is not None:
        expected_closing = opening + total_credits - total_debits
        difference = abs(closing - expected_closing)
        if difference > 1.0:
            warnings.append(f"Balance inconsistency detected: Expected closing balance {expected_closing:.2f}, but found {closing:.2f} (difference: {difference:.2f})")
    return warnings

def post_process_extracted_data(data: Dict[str, Any]) -> Dict[str, Any]:
    if "account_info" in data.get("fields", {}):
        account_info = data["fields"]["account_info"]
        if "account_number" in account_info:
            account_info["account_number"] = mask_account_number(account_info["account_number"])
    if "transactions" in data.get("fields", {}):
        for txn in data["fields"]["transactions"]:
            if "date" in txn:
                original_date = txn["date"]
                normalized = normalize_date(original_date)
                txn["date"] = normalized
    if "summary_values" in data.get("fields", {}):
        summary = data["fields"]["summary_values"]
        for key in ["opening_balance", "closing_balance", "total_credits", "total_debits", "average_daily_balance"]:
            if key in summary:
                summary[key] = normalize_number(summary[key])
    if "transactions" in data.get("fields", {}):
        for txn in data["fields"]["transactions"]:
            if "amount" in txn:
                txn["amount"] = normalize_number(txn["amount"])
            if "balance" in txn:
                txn["balance"] = normalize_number(txn["balance"])
    balance_warnings = validate_balance_consistency(data.get("fields", {}))
    data["_balance_warnings"] = balance_warnings
    return data

def detect_duplicate_transactions(transactions: List[Dict[str, Any]]) -> List[str]:
    seen = set()
    duplicates = []
    for i, txn in enumerate(transactions):
        date = txn.get("date", "")
        amount = txn.get("amount")
        desc = txn.get("description", "")[:50]
        signature = (date, amount, desc)
        if signature in seen:
            duplicates.append(f"Duplicate transaction detected at index {i}: {txn}")
        seen.add(signature)
    return duplicates

def detect_missing_sections(fields: Dict[str, Any]) -> List[str]:
    missing = []
    if "account_info" not in fields:
        missing.append("account_info section is missing")
    else:
        account_info = fields.get("account_info", {})
        if not account_info.get("bank_name"):
            missing.append("bank_name is missing in account_info")
        if not account_info.get("account_holder_name"):
            missing.append("account_holder_name is missing in account_info")
    
    if "summary_values" not in fields:
        missing.append("summary_values section is missing")
    else:
        summary = fields.get("summary_values", {})
        if summary.get("opening_balance") is None:
            missing.append("opening_balance is missing in summary_values")
        if summary.get("closing_balance") is None:
            missing.append("closing_balance is missing in summary_values")
    
    if "transactions" not in fields:
        missing.append("transactions section is missing")
    elif not fields.get("transactions"):
        missing.append("transactions list is empty")
    
    return missing

def process_bank_statement(file_path: str, test_mode: bool = False) -> Dict[str, Any]:
    rotation_warnings = []
    if test_mode:
        statement_text = MOCK_STATEMENT_TEXT
    else:
        file_path_obj = Path(file_path)
        if not file_path_obj.exists():
            raise FileNotFoundError(f"File not found: {file_path}")
        file_ext = file_path_obj.suffix.lower()
        api_key = load_gemini_api_key()
        initialize_gemini(api_key)
        if file_ext == ".pdf":
            statement_text, rotation_warnings = extract_text_from_pdf(file_path)
        elif file_ext in [".png", ".jpg", ".jpeg", ".gif", ".bmp"]:
            statement_text, img_rotation_warnings = extract_text_from_image(file_path)
            rotation_warnings.extend(img_rotation_warnings)
        else:
            raise ValueError(f"Unsupported file format: {file_ext}. Supported: .pdf, .png, .jpg, .jpeg")
    extraction_prompt_template = load_prompt_file("prompt_extraction.txt")
    extraction_prompt = extraction_prompt_template + "\n\nBank Statement Text:\n" + statement_text
    if test_mode:
        extracted_data = {
            "fields": {
                "account_info": {"bank_name": "HDFC Bank", "account_holder_name": "John Doe", "account_number": "****3456", "statement_month": "October", "statement_year": "2024", "account_type": "savings"},
                "summary_values": {"opening_balance": 50000.0, "closing_balance": 75500.0, "total_credits": 54500.0, "total_debits": 29000.0, "average_daily_balance": 85000.0, "overdraft_count": 0, "nsf_count": 0},
                "transactions": [
                    {"date": "2024-10-01", "description": "SALARY CREDIT", "amount": 50000.0, "balance": 100000.0, "category": "Salary"},
                    {"date": "2024-10-05", "description": "ATM WITHDRAWAL - HDFC ATM Mumbai", "amount": -5000.0, "balance": 95000.0, "category": "ATM Cash"},
                    {"date": "2024-10-10", "description": "UPI PAYMENT - Amazon", "amount": -2500.0, "balance": 92500.0, "category": "Shopping"},
                    {"date": "2024-10-15", "description": "TRANSFER TO SAVINGS", "amount": -20000.0, "balance": 72500.0, "category": "Transfer"},
                    {"date": "2024-10-20", "description": "INTEREST CREDIT", "amount": 500.0, "balance": 73000.0, "category": "Interest"},
                    {"date": "2024-10-25", "description": "UPI PAYMENT - Grocery Store", "amount": -1500.0, "balance": 71500.0, "category": "Groceries"},
                    {"date": "2024-10-30", "description": "BONUS CREDIT", "amount": 4000.0, "balance": 75500.0, "category": "Bonus"}
                ]
            },
            "insights": []
        }
    else:
        try:
            extraction_response = call_gemini_with_retry(extraction_prompt)
            extracted_data = extract_json_from_response(extraction_response)
        except Exception as e:
            raise RuntimeError(f"Failed to extract data from statement: {str(e)}")
    extracted_data = post_process_extracted_data(extracted_data)
    if test_mode:
        insights = [
            "Account maintained > ₹50,000 average balance during October.",
            "High frequency of cash withdrawals (1 transaction, ₹5,000 total).",
            "Incoming salary detected on 1 Oct; consider auto-saving setup.",
            "Large single deposit (₹50,000 on 1 Oct) → salary credit.",
            "Multiple UPI transactions detected; potential cashback opportunities."
        ]
    else:
        insights_prompt_template = load_prompt_file("prompt_insights.txt")
        insights_prompt = insights_prompt_template + "\n\nExtracted Data (JSON):\n" + json.dumps(extracted_data["fields"], indent=2)
        try:
            insights_response = call_gemini_with_retry(insights_prompt)
            insights_text = insights_response.strip()
            insights = []
            for line in insights_text.split("\n"):
                line = line.strip()
                if not line:
                    continue
                if line.startswith("-") or line.startswith("•") or line.startswith("*"):
                    insight = line.lstrip("-•*").strip()
                    if insight:
                        insights.append(insight)
                elif line and not line.startswith("#") and not line.startswith("//"):
                    insights.append(line)
            if not insights:
                insights = [line.strip() for line in insights_text.split("\n") if line.strip() and not line.strip().startswith("#")]
        except Exception as e:
            insights = [f"Failed to generate insights: {str(e)}"]
    
    if not isinstance(insights, list):
        insights = [str(insights)]
    
    insights = [str(insight).strip() for insight in insights if insight and str(insight).strip()]
    
    extracted_data["insights"] = insights
    
    balance_warnings = extracted_data.pop("_balance_warnings", [])
    transactions = extracted_data.get("fields", {}).get("transactions", [])
    duplicates = detect_duplicate_transactions(transactions)
    missing_sections = detect_missing_sections(extracted_data.get("fields", {}))
    
    quality = {
        "rotation_warnings": rotation_warnings,
        "balance_warnings": balance_warnings,
        "duplicate_transactions": duplicates,
        "missing_sections": missing_sections
    }
    
    extracted_data["quality"] = quality
    
    return extracted_data

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 process_bank_statement.py <filename> [--test-mode]", file=sys.stderr)
        print("Example: python3 process_bank_statement.py statement.pdf", file=sys.stderr)
        print("Example: python3 process_bank_statement.py statement.pdf --test-mode", file=sys.stderr)
        sys.exit(1)
    
    file_path = sys.argv[1]
    test_mode = "--test-mode" in sys.argv
    
    try:
        result = process_bank_statement(file_path, test_mode=test_mode)
        output = json.dumps(result, indent=2, ensure_ascii=False)
        print(output)
    except Exception as e:
        print(f"Error: {str(e)}", file=sys.stderr)
        sys.exit(1)

