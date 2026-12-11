import json
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
PYTHON = PROJECT / ".venv" / "Scripts" / "python.exe"
if Path(sys.executable).resolve() != PYTHON.resolve():
    sys.exit(subprocess.run([str(PYTHON), "-W", "ignore", __file__]).returncode)

sys.dont_write_bytecode = True
EXPERIMENT = PROJECT / "experiment"
sys.path.insert(0, str(EXPERIMENT))
import joblib
import numpy as np
import pandas as pd
import experiment as ex
from features import make_features

winner = json.loads((EXPERIMENT / "selection_before_test.json").read_text())["winners"]["retained_historical24"]
model_path = EXPERIMENT / winner["model_path"]
print(f"Saved model: {winner['model']} configuration {winner['configuration']} ({winner['model_path']})")
print("Fingerprint (SHA-256) matches the frozen selection:", ex.sha(model_path) == winner["model_sha256"])

model = ex.load_model(winner["slug"], model_path)
pre = joblib.load(EXPERIMENT / winner["preprocessor_path"])
data, _ = ex.clean(EXPERIMENT / "data" / "hotel_bookings.csv")
split = pd.read_csv(EXPERIMENT / "splits" / "membership.csv")[["source_csv_row", "split"]]
data = data.merge(split, on="source_csv_row", validate="one_to_one")

saved_test = json.loads((EXPERIMENT / "test_results.json").read_text())["results"]["retained_historical24"]
saved = {("validation", "every record"): winner["validation"], ("validation", "one copy"): winner["one_copy_validation"],
         ("test", "every record"): saved_test["retained_test"], ("test", "one copy"): saved_test["one_copy_test"]}

print()
print(f"{'Set':<11}{'Records':<14}{'Rows':>7}{'F1':>9}{'Precision':>11}{'Recall':>9}{'Accuracy':>10}{'ROC AUC':>9}   Same as saved")
for part in ["validation", "test"]:
    rows = data.loc[data.split.eq(part)].reset_index(drop=True)
    x = np.asarray(pre.transform(make_features(rows, winner["family"])), dtype=np.float32)
    p = model.predict_proba(x)[:, 1]
    y = rows.is_canceled.to_numpy(dtype=int)
    one = rows.one_copy.to_numpy()
    for label, keep in [("one copy", one), ("every record", np.ones(len(y), dtype=bool))]:
        m = ex.metrics(y[keep], p[keep])
        same = all(abs(m[k] - saved[(part, label)][k]) < 1e-9 for k in ["f1", "precision", "recall", "accuracy", "roc_auc"])
        print(f"{part.capitalize():<11}{label:<14}{m['rows']:>7,}{m['f1']:>9.4f}{m['precision']:>11.4f}{m['recall']:>9.4f}"
              f"{m['accuracy']:>10.4f}{m['roc_auc']:>9.4f}   {same}")
