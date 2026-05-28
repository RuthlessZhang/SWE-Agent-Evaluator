from __future__ import annotations

import json

from swe_eval.dashboard import generate_dashboard


def test_generate_dashboard_from_results_csv(tmp_path):
    csv_path = tmp_path / "results.csv"
    csv_path.write_text(
        "\n".join(
            [
                "run_id,task_id,agent_name,success,reward,failure_type,runtime_sec,changed_files_count,patch_lines,target_tests_passed,full_tests_passed,trajectory_events,file_edit_events,test_run_events,error_events,token_sent,token_cache_hit,token_received,changed_files,output_dir",
                "run_1,task_1,aider,True,1.3,none,10,1,2,True,True,12,1,2,0,100,50,20,app.py,outputs/runs/run_1",
                "run_2,task_1,openhands,True,1.3,none,20,1,1,True,True,15,1,2,0,0,0,0,app.py,outputs/runs/run_2",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    html_path, analysis_path, data_path = generate_dashboard(
        results_csv=csv_path,
        output_dir=tmp_path / "dashboard",
    )

    assert html_path.exists()
    assert analysis_path.exists()
    data = json.loads(data_path.read_text(encoding="utf-8"))
    assert data["overview"]["runs"] == 2
    assert data["overview"]["success_rate"] == 1.0
    assert "Runtime leader: aider" in analysis_path.read_text(encoding="utf-8")
