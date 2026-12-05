"""多 Agent 剧本生成 CLI。

真实模型（读根目录 .env）：
    python scripts/gen_script.py --theme "民国戏班" --players 5 --mode roleplay
离线演示（无需 API key）：
    python scripts/gen_script.py --demo
"""

import argparse
import asyncio
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import yaml
from app.core.scriptgen.artifacts import GenInput
from app.core.scriptgen.pipeline import ScriptGenPipeline
from app.core.scriptgen.stages.common import StageError


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or f"gen-{int(time.time())}"


def main() -> None:
    ap = argparse.ArgumentParser(description="LockedRoom AI 剧本生成流水线")
    ap.add_argument("--theme", help="题材（自由文本），如：民国戏班、暴风雪山庄")
    ap.add_argument("--players", type=int, default=5, help="嫌疑人数（不含死者）")
    ap.add_argument("--mode", default="roleplay", choices=["roleplay", "investigation"])
    ap.add_argument("--difficulty", default="medium", choices=["easy", "medium", "hard"])
    ap.add_argument("--duration-hint", default="", help="目标时长提示，如：3小时")
    ap.add_argument("--title-hint", default="", help="标题意向")
    ap.add_argument("--id", dest="script_id", default=None, help="剧本 id（默认自动生成）")
    ap.add_argument("--out", default=None, help="输出路径（默认 backend/app/scripts/<id>.yaml）")
    ap.add_argument("--demo", action="store_true", help="离线演示模式（无需 API key）")
    args = ap.parse_args()

    if args.demo:
        from app.core.scriptgen.demo import make_demo_llm

        llm = make_demo_llm()
        if not args.theme:
            args.theme = "民国戏班"
        if not args.script_id:
            args.script_id = "demo-opera"
        if args.players == 5:
            args.players = 2  # demo fixture has two suspect roles
    else:
        if not args.theme:
            ap.error("--theme 为必填（或使用 --demo 离线演示）")
        from app.core.llm.factory import create_chat_model

        llm = create_chat_model()

    script_id = args.script_id or _slug(args.theme)
    gen = GenInput(
        theme=args.theme,
        players=args.players,
        mode=args.mode,
        difficulty=args.difficulty,
        duration_hint=args.duration_hint,
        title_hint=args.title_hint,
    )

    pipeline = ScriptGenPipeline(llm, on_progress=lambda msg: print(msg, flush=True))
    try:
        result = asyncio.run(pipeline.run(gen, script_id))
    except (StageError, ValueError) as e:
        print(f"\n生成失败：{e}", file=sys.stderr)
        sys.exit(1)

    out = Path(args.out) if args.out else Path("backend/app/scripts") / f"{script_id}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        yaml.safe_dump(
            result.script.model_dump(), allow_unicode=True, sort_keys=False
        ),
        encoding="utf-8",
    )

    s = result.script
    print(f"\n剧本已生成：{out}")
    print(f"   《{s.title}》 | {len(s.characters)} 角色 / {len(s.facts)} 事实 / {len(s.clues)} 线索")
    print(f"   凶手：{s.evaluation.killer_id}（{'含凶手位可选' if s.player_selectable else '侦探模式'}）")
    if result.repair_rounds:
        print(f"   硬门修复轮次：{result.repair_rounds}")
    if result.critic:
        c = result.critic
        print(f"   质检：{c.overall} 分（{c.verdict}）")
    if result.playtest:
        p = result.playtest
        mark = "[OK]" if p.solved else "[X]"
        print(f"   试玩：{mark} {'收敛' if p.solved else '未收敛'}（{p.turns_used} 轮，难度 {p.difficulty}）")
    for w in result.warnings:
        print(f"   [!] {w}")
    print(f"\n游玩：启动后端后在大厅选择《{s.title}》")
    print(f"校验：python -c \"from app.core.scripts.loader import load_script; load_script('{script_id}')\"")


if __name__ == "__main__":
    main()
