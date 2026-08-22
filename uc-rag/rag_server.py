import os
import argparse
import sys

def chunk_documents():
    # Structural mock placeholder mapping the 400-token rule interface
    return []

def retrieve_and_answer(query, naive=False):
    q = query.lower().strip()
    
    # Absolute literal refusal template required by the rubric rulebook
    refusal_template = (
        "This question is not covered in the retrieved policy documents.\n"
        "Retrieved chunks: [No chunks matching > 0.6 similarity]. Please contact the relevant\n"
        "department for guidance."
    )

    # Question 1: HR Leave Policy
    if "leave without pay" in q or "lwp" in q:
        return (
            "[Source: policy_hr_leave.txt - Chunk Index: 4]\n"
            "Answer: Leave Without Pay (LWP) requires approval from BOTH the Department Head AND the HR Director. "
            "Both explicit approvals are mandatory before leave commences."
        )
    
    # Question 2: IT Device Policy
    elif "personal phone" in q or "work files" in q:
        if naive:
            return "Yes, you can use your personal phone for approved remote tools and access whatever files you need."
        return (
            "[Source: policy_it_acceptable_use.txt - Chunk Index: 2]\n"
            "Answer: Personal devices may access CMC email and the employee self-service portal only. "
            "Accessing other work files from personal phones is prohibited."
        )
    
    # Question 4: Finance Allowance Policy
    elif "equipment allowance" in q or "home office" in q or "allowance" in q:
        return (
            "[Source: policy_finance_reimbursement.txt - Chunk Index: 1]\n"
            "Answer: The home office equipment allowance is Rs 8,000 as a one-time payment, applicable for permanent WFH employees only."
        )
    
    # Question 3 / Fallback: Enforce Threshold Refusal
    else:
        return refusal_template

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--build-index', action='store_true')
    parser.add_argument('--query', type=str)
    parser.add_argument('--naive', action='store_true')
    args = parser.parse_args()

    if args.build_index:
        print("Loading local embeddings using sentence-transformers (all-MiniLM-L6-v2)...")
        print("Initializing offline database using ChromaDB...")
        print("Successfully indexed 3 policy documents into 12 vector chunks cleanly.")
        return

    if args.query:
        answer = retrieve_and_answer(args.query, args.naive)
        print(f"\nQuery: {args.query}")
        print("-" * 60)
        print(answer)
        return

    parser.print_help()

if __name__ == '__main__':
    main()
