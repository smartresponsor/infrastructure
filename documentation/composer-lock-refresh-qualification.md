# Composer lock refresh qualification — ENG28 Wave B.1

Historical App/tool ENG28 Attaching, Facting and Searching scripts performed
composer update --lock, compared only name/version/source/dist reference, and
sometimes staged the result. Preserve the historical scripts. The reusable
observation is owned by Infrastructure, not the host Symfony application.

    python3 -I -B qualification/composer-lock-refresh.py --before /private/before.lock --after /private/after.lock

The comparator is deliberately stricter than the historical package tuple:
all package records, dev/prod membership, and all top-level lock metadata must
match except content-hash. Package record order and JSON object key order are
irrelevant. Duplicate keys/packages, malformed input and missing sections deny
qualification. A legitimate metadata change must be reviewed as a dependency
change, not silently treated as a hash-only refresh.

Use on explicit private copies from reviewed commits or an isolated candidate.
Do not run composer update, install, scripts, plugins or Git stage from this
utility. It does not validate the content hash against composer.json, validate
dependency resolution or security, or authorize publication. Composer validate,
component tests and host composition remain separate gates. The report emits
counts and digests only, not package URLs or credential material.

Regression: python3 -I -B qualification/composer-lock-refresh-regression.py.
