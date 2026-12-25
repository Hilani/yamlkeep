<!-- What does it change, and why? A bug fix needs a test that fails without it. -->

- [ ] `python -m pytest`, `mypy` and `ruff check .` pass
- [ ] For changes in `core/`: `blood lint core cabi`, `blood test core --release`, and `python tools/fuzz.py --minutes 5`
