"""Disabled legacy WordPress writer; retained only as a safe compatibility path.

The original source is preserved as text in the P1-SAFE-WP-001 local backup.
Use the protected draft delivery workflow with valid QA and authorization.
Importing this module has no configuration, database, scheduler or HTTP effects.
"""


def main():
    raise SystemExit(
        "LEGACY_WORDPRESS_WRITE_DISABLED: use the protected WordPress draft "
        "workflow with valid QA and authorization."
    )


if __name__ == "__main__":
    main()
