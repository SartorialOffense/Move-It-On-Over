#!/usr/bin/env python3
"""Extract embedded Python code from starting_point.md."""

import re
from pathlib import Path

def extract_code_blocks(markdown_file):
    """Extract Python code blocks from markdown file."""

    with open(markdown_file, 'r') as f:
        content = f.read()

    # Pattern to match code blocks with filenames (backticks around filename)
    pattern = r'### `(\w+\.py)`\s*```python\n(.*?)```'
    matches = re.findall(pattern, content, re.DOTALL)

    extracted_files = []
    for filename, code in matches:
        # Clean up the code (remove any leading/trailing whitespace)
        code = code.strip()

        # Write the file
        output_path = Path(filename)
        output_path.write_text(code + '\n')

        lines = len(code.splitlines())
        print(f"✓ Extracted {filename} ({lines} lines)")
        extracted_files.append(filename)

    return extracted_files

def main():
    """Main extraction process."""
    print("Extracting Python code from starting_point.md...")
    print("-" * 50)

    markdown_file = Path('docs/starting_point.md')
    if not markdown_file.exists():
        print(f"❌ Error: {markdown_file} not found")
        return 1

    try:
        files = extract_code_blocks(markdown_file)
        print("-" * 50)
        print(f"✅ Successfully extracted {len(files)} files:")
        for f in files:
            print(f"   - {f}")
    except Exception as e:
        print(f"❌ Error during extraction: {e}")
        return 1

    return 0

if __name__ == "__main__":
    exit(main())
