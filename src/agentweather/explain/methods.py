"""The explanation methods. shap, lime and keras are imported inside the functions."""

import numpy as np
import pandas as pd


SEED = 42
LIME_SAMPLES = 5000


def _mean_abs(values) -> np.ndarray:
    return np.abs(np.asarray(values)).mean(axis=0)


def tree_shap(estimator, inputs: pd.DataFrame) -> pd.Series:
    """Mean absolute SHAP value per feature of a tree ensemble."""
    import shap

    # Additivity checks fail on float noise in large forests.
    values = shap.TreeExplainer(estimator).shap_values(inputs, check_additivity=False)
    return pd.Series(_mean_abs(values), index=inputs.columns)


def classifier_shap(classifier, inputs: pd.DataFrame) -> pd.Series:
    """Mean absolute SHAP value of the probability of the second class."""
    import shap

    values = shap.TreeExplainer(classifier).shap_values(inputs, check_additivity=False)
    values = values[1] if isinstance(values, list) else np.asarray(values)[..., 1]
    return pd.Series(_mean_abs(values), index=inputs.columns)


def linear_shap(pipeline, inputs: pd.DataFrame, background: pd.DataFrame) -> pd.Series:
    """Ridge in a scaler pipeline: explain the linear step on the scaled inputs."""
    import shap

    scaler, model = pipeline[:-1], pipeline[-1]
    scaled = scaler.transform(inputs)
    explainer = shap.LinearExplainer(model, scaler.transform(background))
    return pd.Series(_mean_abs(explainer.shap_values(scaled)), index=inputs.columns)


def lstm_shap(network, windows: np.ndarray, background: np.ndarray, outputs: list[int],
              target_std: np.ndarray, names: tuple[str, ...]) -> pd.Series:
    """Mean absolute gradient-SHAP per input feature, summed over the time steps.

    Values are in the units of the model's output times its standard deviation,
    that is in real units, averaged over the chosen outputs (two for sin/cos).
    A wrapper with only the chosen outputs keeps it fast: all outputs at once
    took 80 s instead of 6 s.
    """
    import keras
    import shap

    np.random.seed(SEED)
    keras.utils.set_random_seed(SEED)
    inputs = keras.Input(windows.shape[1:])
    chosen = keras.layers.Lambda(lambda z: z[:, outputs[0] : outputs[-1] + 1])(network(inputs))
    wrapper = keras.Model(inputs, chosen)
    values = np.asarray(shap.GradientExplainer(wrapper, background).shap_values(windows, nsamples=100))
    if values.ndim == 3:
        values = values[..., None]
    per_feature = np.abs(values).mean(axis=0).sum(axis=0)  # (features, outputs)
    scaled = per_feature * np.asarray(target_std)[outputs]
    return pd.Series(scaled.mean(axis=1), index=list(names))


def lime_local(predict, training: np.ndarray, instance: np.ndarray, names: list[str],
               samples: int | None = None) -> tuple[pd.Series, float]:
    """Signed LIME weights of one row and the R squared of LIME's local fit.

    No binning of values: each weight is the change in the output per standard
    deviation of that input, around this row.
    """
    from lime.lime_tabular import LimeTabularExplainer

    explainer = LimeTabularExplainer(
        training, feature_names=names, mode="regression", discretize_continuous=False,
        random_state=SEED,
    )
    explanation = explainer.explain_instance(
        instance, predict, num_features=len(names), num_samples=samples or LIME_SAMPLES
    )
    weights = pd.Series(dict(explanation.as_list()), dtype=float).reindex(names).fillna(0.0)
    return weights, float(explanation.score)


def permutation_importance(error, windows: np.ndarray, names: tuple[str, ...]) -> pd.Series:
    """Rise in error when one input is shuffled across windows (all its time steps).

    ``error(windows)`` returns the model's error on windows with known targets.
    This is not SHAP: it says how much the error grows, not how the output depends
    on the input.
    """
    rng = np.random.default_rng(SEED)
    base = error(windows)
    result = {}
    for position, name in enumerate(names):
        shuffled = windows.copy()
        shuffled[:, :, position] = shuffled[rng.permutation(len(shuffled)), :, position]
        result[name] = error(shuffled) - base
    return pd.Series(result)
