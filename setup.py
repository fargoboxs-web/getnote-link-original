from __future__ import annotations

from pathlib import Path

from setuptools import find_packages, setup

ROOT = Path(__file__).parent
README = ROOT / "README.md"

setup(
    name="getnote-link-original",
    version="0.1.0",
    description="Fetch the verbatim 链接原文 (original linked source) of Get笔记 link-notes — the gap the official getnote CLI doesn't expose.",
    long_description=README.read_text(encoding="utf-8") if README.exists() else "",
    long_description_content_type="text/markdown",
    url="https://github.com/fargoboxs-web/getnote-link-original",
    packages=find_packages(include=["getnote_original", "getnote_original.*"]),
    python_requires=">=3.10",
    install_requires=["click>=8.0.0"],
    extras_require={"dev": ["pytest>=7.0.0"]},
    entry_points={
        "console_scripts": [
            "getnote-original=getnote_original.getnote_cli:main",
        ],
    },
    package_data={"getnote_original": ["README.md", "tests/TEST.md"]},
    include_package_data=True,
    zip_safe=False,
)
