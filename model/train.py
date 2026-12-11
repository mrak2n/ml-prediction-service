import json
import pickle
from pathlib import Path

from sklearn.datasets import load_digits
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split


def main():
    features, classes = load_digits(return_X_y=True)
    x_train, x_holdout, y_train, y_holdout = train_test_split(
        features, classes, test_size=0.25, stratify=classes, random_state=42
    )
    model = RandomForestClassifier(n_estimators=100, random_state=42, n_jobs=1)
    model.fit(x_train, y_train)
    accuracy = float(model.score(x_holdout, y_holdout))

    path = Path(__file__).with_name("model.pkl")
    with path.open("wb") as file:
        pickle.dump(model, file, protocol=pickle.HIGHEST_PROTOCOL)
    path.with_suffix(".json").write_text(json.dumps({"accuracy": accuracy, "holdout_samples": len(y_holdout)}))
    print(f"Trained Random Forest with {model.n_features_in_} features. Holdout accuracy: {accuracy:.4f}")


if __name__ == "__main__":
    main()
