# Measuring agent tool choice, spending, and task outcomes

These scripts reproduce two research analyses for the 29 November 2026 Verovo working paper. The retail analysis uses the two frozen τ²-bench retail result files for GPT-4.1 and Claude 3.7 Sonnet. The retrieval experiment uses BEIR FiQA and a locally executed Qwen2.5-0.5B-Instruct model. Each script documents its arguments with `--help`. Python's standard library suffices for retail analysis and retrieval scoring. Model replay additionally requires Apple Silicon and the MLX dependencies recorded in the experiment lock. Plotting uses Matplotlib.

| Analysis | Entry point | Output |
|---|---|---|
| Retail calls, tool participation, final batches, and error flags across all assigned runs | [retail_metrics.py](retail_metrics.py) | Per-run, per-tool and per-outcome CSV tables |
| Change of the first tool in a review queue | [decision_reversal.py](decision_reversal.py) | Tied top sets for each task and a task-bootstrap summary |
| Randomized menus on 48 retrieval questions | [retrieval_pilot.py](retrieval_pilot.py) | Assignment and decision records including abstentions |
| Fixed menus with masked search implementation on 96 held-out questions | [blinded_replacement.py](blinded_replacement.py) | Disjoint assignments, actual model choices and returned IDs |
| Outcome scoring from independent, upstream relevance labels | [score_retrieval.py](score_retrieval.py) | Per-question hits, all assigned runs and paired contrasts |
| Compare use-based and intervention-based decisions | [compare_proxies.py](compare_proxies.py) | Decisions, comparison coverage and disagreement where defined |
| Figure from the two analysis summaries | [plot_results.py](plot_results.py) | Review-priority sensitivity and masked-backend hit-rate contrasts |

The paper’s research package contains the local pre-run locks, hashed protocols, model file hashes, assignments, decisions and data cards. Reuse the frozen upstream files for comparable results. The cost and acceptance fields in these studies reflect the available evidence. The public simulations record estimated model costs. The local retrieval experiments supply relevance judgments and have no supplier transaction to reconcile.

The τ² source release is fixed to June 2025. The FiQA dataset and relevance judgments are distributed in the BEIR format. The locally executed model uses a pinned MLX conversion of the Qwen model. [τ² source release](https://github.com/sierra-research/tau2-bench/tree/37199f36924c8896f5e048360691f8476cd89ba1/data/tau2/results/final) · [BEIR FiQA](https://huggingface.co/datasets/BeIR/fiqa) · [FiQA judgments](https://huggingface.co/datasets/BeIR/fiqa-qrels) · [Model revision](https://huggingface.co/mlx-community/Qwen2.5-0.5B-Instruct-4bit/tree/a5339a4131f135d0fdc6a5c8b5bbed2753bbe0f3)
