-- Run once after `databricks bundle deploy` has created the silver schema
-- (resources/schemas.yml), and before the Lakeflow pipeline's first run --
-- silver_member_eligibility.sql and silver_matchpath_domains.sql both call this function.
-- Paste into the Databricks SQL editor in your workspace (SQL > SQL Editor) and run.
--
-- The original (BigQuery + DuckDB) version of this project hand-rolled Soundex in SQL
-- using translate/replace, specifically to avoid regex backreferences -- BigQuery's RE2
-- engine doesn't support them in patterns, only DuckDB does, and the project needed one
-- expression that ran identically on both. A single-target Unity Catalog Python function
-- has no such constraint: Python's `re` module supports backreferences natively, so the
-- "collapse adjacent duplicate digits" step below is a direct one-line regex rather than
-- the original's three-pass digit-doubling workaround.
--
-- One real platform constraint found empirically, not documented anywhere I could find
-- beforehand: a Unity Catalog Python SQL function's body rejects any indented block (an
-- `if:` with a nested suite raises "IndentationError: expected an indented block", even
-- when the file's indentation is verified correct) -- the body must be a flat sequence of
-- top-level statements ending in one `return` built from conditional expressions, not
-- `if`/`return` control flow. Verified against a real Free Edition workspace before this
-- was written into the pipeline's own SQL.

CREATE OR REPLACE FUNCTION mdm.silver.soundex_key(name STRING)
RETURNS STRING
COMMENT 'Textbook Soundex: first letter + up to 3 digit codes, zero-padded to length 4.'
LANGUAGE PYTHON
AS $$
import re
cleaned = re.sub(r'[^A-Z]', '', (name or '').upper())
table = str.maketrans('AEIOUHWYBFPVCGJKQSXZDTLMNR', '00000000111122222222334556')
collapsed = re.sub(r'(.)\1+', r'\1', cleaned.translate(table))
digits = collapsed[1:].replace('0', '')
return None if (name is None or cleaned == '') else (cleaned[0] + digits + '000')[:4]
$$;
