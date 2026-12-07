"""Offline bounded-workflow evaluation. Run: python -m app.evaluation.

The current harness checks arithmetic and quota-failure behavior. Historical
open-ended-loop results are retained under eval/results/.
"""
import asyncio
from eval.reliability import main

if __name__ == "__main__":
    asyncio.run(main())
