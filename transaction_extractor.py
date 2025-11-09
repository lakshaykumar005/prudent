import re


def extract_transactions(log: str) -> list[tuple[str, float, str]]:
    pattern = r'TXN:\s*([A-Z]+)\s*\|\s*AMT:\s*([\d,]+(?:\.\d+)?)\s*\|\s*ID:\s*([A-Za-z0-9]+)'
    
    matches = re.findall(pattern, log)
    result = []
    
    for match in matches:
        txn_type, amount_str, txn_id = match
        amount_clean = amount_str.replace(',', '')
        
        if not amount_clean:
            continue
            
        try:
            amount = float(amount_clean)
        except ValueError:
            continue
        
        result.append((txn_type, amount, txn_id))
    
    return result


if __name__ == "__main__":
    import sys
    log = sys.stdin.read()
    result = extract_transactions(log)
    print("assert extract_transactions(log) ==", result)
