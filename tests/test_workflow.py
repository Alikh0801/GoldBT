"""Analiz workflow-u: özü (cədvəllə) başlamır, saytdakı düymə üçün lazım olanları yerləşdirməyə ötürür."""
from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "analyze.yml"


def test_analysis_starts_only_by_hand_or_site_button():
    wf = yaml.safe_load(WF.read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))  # YAML 1.1 "on" açarını True kimi oxuyur
    assert set(on) == {"workflow_dispatch"}
    assert on["workflow_dispatch"]["inputs"]["mode"]["default"] == "full"


def test_deploy_passes_button_settings_to_site():
    wf = yaml.safe_load(WF.read_text(encoding="utf-8"))
    deploy = next(s for s in wf["jobs"]["analyze"]["steps"] if s.get("name", "").startswith("Saytı Vercel"))
    for name in ("GH_DISPATCH_TOKEN", "ANALYZE_CODE"):
        assert deploy["env"][name] == f"${{{{ secrets.{name} }}}}"
        assert f'--env {name}="${name}"' in deploy["run"]
    assert '--env GH_REPO="$GITHUB_REPOSITORY"' in deploy["run"]
    assert '--env GH_REF="$GITHUB_REF_NAME"' in deploy["run"]


def test_research_workflow_manual_and_read_only():
    wf = yaml.safe_load((WF.parent / "research.yml").read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    assert set(on) == {"workflow_dispatch"}
    assert wf["permissions"] == {"contents": "read"}
    steps = wf["jobs"]["research"]["steps"]
    run = next(s for s in steps if s.get("name") == "Araşdırma")
    # yeganə sirr Twelve Data açarıdır; araşdırma növü əl ilə seçilir (rules / filters / levels)
    assert run["env"] == {"TWELVEDATA_API_KEY": "${{ secrets.TWELVEDATA_API_KEY }}",
                          "STUDY": "${{ inputs.study || 'rules' }}", "PAIR": "${{ inputs.pair || 'xauusd' }}"}
    assert on["workflow_dispatch"]["inputs"]["study"]["options"] == ["rules", "filters", "levels", "entries"]
    assert on["workflow_dispatch"]["inputs"]["pair"]["options"] == ["xauusd"]
    assert '--pair "$PAIR" --study "$STUDY" --cache "$cache"' in run["run"]
    assert not any("vercel" in str(s).lower() for s in steps)


def test_each_run_analyzes_one_pair():
    """Alət əl ilə və ya saytdan seçilir; backtest və analiz eyni aləti, vəziyyət hər iki faylı saxlayır."""
    from goldbt.config import PAIRS

    wf = yaml.safe_load(WF.read_text(encoding="utf-8"))
    on = wf.get("on", wf.get(True))
    pair = on["workflow_dispatch"]["inputs"]["pair"]
    assert pair["options"] == list(PAIRS) and pair["default"] == "xauusd"
    assert "inputs.pair" in wf["run-name"]
    steps = {s.get("name"): s for s in wf["jobs"]["analyze"]["steps"]}
    for name, cmd in (("Keçmiş data yoxlaması (həftədə bir)", "backtest"), ("Analiz, sayt və Telegram", "analyze")):
        assert steps[name]["env"]["PAIR"] == "${{ inputs.pair || 'xauusd' }}"
        assert f'python -m goldbt {cmd} --pair "$PAIR"' in steps[name]["run"]
    assert "state/*.json" in steps["Vəziyyəti saxla"]["if"]
    assert wf["concurrency"] == {"group": "goldbt-analyze", "cancel-in-progress": False}  # alətlər növbə ilə


def test_removed_pair_state_is_dropped_after_restore():
    """EUR/USD-nin vəziyyəti keşdən bərpa olunandan dərhal sonra silinir: növbəti saxlamaya düşmür."""
    wf = yaml.safe_load(WF.read_text(encoding="utf-8"))
    names = [s.get("name") for s in wf["jobs"]["analyze"]["steps"]]
    i = names.index("Əvvəlki vəziyyəti bərpa et")
    assert names[i + 1] == "Çıxarılmış alətin vəziyyətini sil"
    assert "rm -f state/eurusd.json" in wf["jobs"]["analyze"]["steps"][i + 1]["run"]
