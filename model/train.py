import pickle
from pathlib import Path

from sklearn.datasets import load_wine
from sklearn.ensemble import RandomForestClassifier


def main():
    features, classes = load_wine(return_X_y=True)
    model = RandomForestClassifier(n_estimators=100, random_state=42, n_jobs=1)
    model.fit(features, classes)

    path = Path(__file__).with_name("model.pkl")
    with path.open("wb") as file:
        pickle.dump(model, file, protocol=pickle.HIGHEST_PROTOCOL)
    print(f"Trained Random Forest with {model.n_features_in_} features. Saved {path}")


if __name__ == "__main__":
    main()
