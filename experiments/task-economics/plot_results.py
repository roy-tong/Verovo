"""Plot the retail queue reversals and the masked retrieval contrasts."""

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties, fontManager


def draw(retail, retrieval, output):
    face = Path("/System/Library/Fonts/STHeiti Light.ttc")
    if face.exists():
        fontManager.addfont(face)
        plt.rcParams["font.family"] = FontProperties(fname=face).get_name()
    else:
        plt.rcParams["font.family"] = ["Noto Sans CJK SC", "Microsoft YaHei", "sans-serif"]
    plt.rcParams.update({"font.size": 11, "axes.unicode_minus": False, "axes.axisbelow": True})
    fig, (left, right) = plt.subplots(1, 2, figsize=(11.4, 3.5))
    fig.subplots_adjust(left=0.155, right=0.963, top=0.77, bottom=0.23, wspace=0.63)
    for ax in (left, right):
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.spines["bottom"].set_color("#839298")
        ax.tick_params(axis="y", length=0, pad=8)
        ax.grid(axis="x", color="#e1e6e7", linewidth=0.8)
        ax.set_ylim(2.6, -0.6)
    left.set_title("客服任务中，谁排在复核名单的首位？", loc="left", fontsize=13, pad=17)
    rows = [r for r in retail["results"] if r["cohort"] == "pooled"]
    for y, row in enumerate(rows):
        rate = row["necessary_rate"]*100
        low, high = (v*100 for v in row["necessary_rate_bootstrap_95"])
        left.hlines(y, low, high, color="#237773", lw=2)
        left.plot(rate, y, "o", color="#125950", markersize=6)
        left.annotate(f"{row['necessarily_changed']}/{row['rankable']}", (high, y), xytext=(4, 4),
                      textcoords="offset points", color="#125950", fontsize=10)
    left.set(yticks=range(3), yticklabels=["参与 / 末轮", "参与 / 调用量", "末轮 / 调用量"],
             xlim=(-3, 109), xticks=[0, 25, 50, 75, 100], xlabel="首位工具必然更换的任务比例（%）")
    right.set_title("工具呈现相同时，替换检索实现有什么影响？", loc="left", fontsize=13, pad=17)
    right.axvline(0, color="#75878b", lw=1, linestyle="--")
    for y, row in enumerate(retrieval["paired_comparisons"]):
        effect = row["difference"]*100
        low, high = (v*100 for v in row["paired_bootstrap_95"])
        right.hlines(y, low, high, color="#42619a", lw=2)
        right.plot(effect, y, "o", color="#2c4981", markersize=6)
        right.annotate(f"{effect:+.1f}", (effect, y), xytext=(0, 7), ha="center",
                       textcoords="offset points", color="#2c4981", fontsize=10)
    right.set(yticks=range(3), yticklabels=["词组 / 基础", "稀有词 / 基础", "词组 / 稀有词"],
              xlim=(-12, 15), xticks=[-10, -5, 0, 5, 10, 15], xlabel="前五篇命中率之差（百分点）")
    fig.text(0.037, 0.035, "左图按 114 个基础任务重抽。右图来自另一批 96 道检索题。线段为任务级 95% 重抽区间，右图次比较未作多重校正。", fontsize=10, color="#48585e")
    fig.savefig(output, dpi=175, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("retail", "retrieval", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    draw(json.loads(args.retail.read_text()), json.loads(args.retrieval.read_text()), args.output)
