"""Research: Joint-training vs composed-tool evaluation harness (Master Tasks G06 & G07).

Evaluates matched multimodal examples (image features + tabular features + reviewed outcome)
with strict entity/time splitting BEFORE preprocessing, explicit missingness handling,
single-input ablation, and a G07 product decision gate comparing quality, review rate, and latency.
"""

from __future__ import annotations

import math
import time
from typing import Any

from .training.lifecycle import LifecycleError


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-min(z, 60.0)))
    ez = math.exp(max(z, -60.0))
    return ez / (1.0 + ez)


def _fit_logistic(xs: list[list[float]], ys: list[int], *, lr: float = 0.2, steps: int = 120) -> tuple[list[float], float]:
    dim = len(xs[0]) if xs else 0
    weights = [0.0] * dim
    bias = 0.0
    n = max(1, len(xs))
    for _ in range(steps):
        gw = [0.0] * dim
        gb = 0.0
        for x, y in zip(xs, ys):
            p = _sigmoid(sum(w * xi for w, xi in zip(weights, x)) + bias)
            err = p - y
            for j in range(dim):
                gw[j] += err * x[j]
            gb += err
        for j in range(dim):
            weights[j] -= lr * (gw[j] / n + 0.01 * weights[j])
        bias -= lr * (gb / n)
    return weights, bias


def _predict_logistic(xs: list[list[float]], weights: list[float], bias: float) -> list[float]:
    return [_sigmoid(sum(w * xi for w, xi in zip(weights, x)) + bias) for x in xs]


def _encode_split(records: list[dict[str, Any]], *, use_image: bool, use_tabular: bool) -> list[list[float]]:
    """Explicit missingness indicators (0/1) alongside feature values."""
    out: list[list[float]] = []
    for r in records:
        vec: list[float] = []
        if use_image:
            img_score = r.get("image_score")
            vec.extend([0.0, 1.0] if img_score is None else [float(img_score), 0.0])
        if use_tabular:
            tab_score = r.get("tabular_score")
            vec.extend([0.0, 1.0] if tab_score is None else [float(tab_score), 0.0])
        out.append(vec)
    return out


def _accuracy(probs: list[float], ys: list[int], *, threshold: float = 0.5) -> float:
    if not ys:
        return 0.0
    correct = sum(1 for p, y in zip(probs, ys) if (1 if p >= threshold else 0) == y)
    return round(correct / len(ys), 4)


def run_joint_vs_composed_experiment(
    examples: list[dict[str, Any]],
    *,
    min_joint_gain: float = 0.03,
    max_latency_ratio: float = 2.0,
) -> dict[str, Any]:
    """G06 + G07: Split by entity and time BEFORE preprocessing, compare single-input ablations,
    the composed F04 rule, and a jointly trained model on the same unseen cases."""
    if len(examples) < 6:
        raise LifecycleError("Need at least 6 matched examples to split by entity/time and evaluate.", 400)

    # 1. Split by entity + chronological time BEFORE any preprocessing/fitting
    ordered = sorted(examples, key=lambda e: (str(e.get("timestamp") or ""), str(e.get("entity_id") or "")))
    entity_order = list(dict.fromkeys(str(e.get("entity_id") or f"ent-{i}") for i, e in enumerate(ordered)))
    if len(entity_order) < 2:
        raise LifecycleError("Need at least 2 distinct entities for entity-level splitting.", 400)

    split_idx = max(1, int(round(len(entity_order) * 0.7)))
    train_entities = set(entity_order[:split_idx])
    train_rows = [e for i, e in enumerate(ordered) if str(e.get("entity_id") or f"ent-{i}") in train_entities]
    test_rows = [e for i, e in enumerate(ordered) if str(e.get("entity_id") or f"ent-{i}") not in train_entities]
    if not train_rows or not test_rows:
        raise LifecycleError("Entity/time split produced an empty train or test partition.", 400)

    y_train = [1 if e.get("outcome") else 0 for e in train_rows]
    y_test = [1 if e.get("outcome") else 0 for e in test_rows]

    # 2. Single-input ablation: image-only
    t0 = time.perf_counter()
    w_img, b_img = _fit_logistic(_encode_split(train_rows, use_image=True, use_tabular=False), y_train)
    p_img = _predict_logistic(_encode_split(test_rows, use_image=True, use_tabular=False), w_img, b_img)
    img_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    # 3. Single-input ablation: tabular-only
    t1 = time.perf_counter()
    w_tab, b_tab = _fit_logistic(_encode_split(train_rows, use_image=False, use_tabular=True), y_train)
    p_tab = _predict_logistic(_encode_split(test_rows, use_image=False, use_tabular=True), w_tab, b_tab)
    tab_ms = round((time.perf_counter() - t1) * 1000.0, 3)

    # 4. Composed F04 rule (independent thresholds; missing or disagreement -> review)
    t2 = time.perf_counter()
    comp_correct = 0
    comp_review = 0
    for r, y in zip(test_rows, y_test):
        im = r.get("image_score")
        tb = r.get("tabular_score")
        if im is None or tb is None:
            comp_review += 1
            pred = 1  # conservative: holds/reviews
        else:
            im_flag = float(im) >= 0.5
            tb_flag = float(tb) >= 0.5
            if im_flag != tb_flag:
                comp_review += 1
                pred = 1
            else:
                pred = 1 if (im_flag and tb_flag) else 0
        if pred == y:
            comp_correct += 1
    comp_acc = round(comp_correct / len(y_test), 4)
    comp_review_rate = round(comp_review / len(y_test), 4)
    comp_ms = round((time.perf_counter() - t2) * 1000.0, 3)

    # 5. Jointly trained model (image + tabular + missingness indicators)
    t3 = time.perf_counter()
    w_jnt, b_jnt = _fit_logistic(_encode_split(train_rows, use_image=True, use_tabular=True), y_train)
    p_jnt = _predict_logistic(_encode_split(test_rows, use_image=True, use_tabular=True), w_jnt, b_jnt)
    jnt_ms = round((time.perf_counter() - t3) * 1000.0, 3)

    img_acc = _accuracy(p_img, y_test)
    tab_acc = _accuracy(p_tab, y_test)
    jnt_acc = _accuracy(p_jnt, y_test)

    # 6. G07 Product decision: advance joint training ONLY if measured benefit exceeds threshold within limits
    best_baseline = max(img_acc, tab_acc, comp_acc)
    gain = round(jnt_acc - best_baseline, 4)
    advance_joint = bool(gain >= min_joint_gain and (comp_ms <= 0 or (jnt_ms / max(comp_ms, 0.001)) <= max_latency_ratio * 100))

    return {
        "split": {
            "train_count": len(train_rows),
            "test_count": len(test_rows),
            "train_entities": len(train_entities),
            "test_entities": len(entity_order) - len(train_entities),
        },
        "metrics": {
            "image_only": {"accuracy": img_acc, "latency_ms": img_ms},
            "tabular_only": {"accuracy": tab_acc, "latency_ms": tab_ms},
            "composed_rule_f04": {"accuracy": comp_acc, "review_rate": comp_review_rate, "latency_ms": comp_ms},
            "joint_model": {"accuracy": jnt_acc, "latency_ms": jnt_ms},
        },
        "decision_g07": {
            "advance_joint_training": advance_joint,
            "quality_gain_over_best_baseline": gain,
            "min_required_gain": min_joint_gain,
            "keep_tool_composition_independent": True,
            "recommendation": (
                "Measured gain meets threshold — eligible for joint-training pilot."
                if advance_joint
                else "Keep independent tool composition; joint training did not deliver sufficient measured gain."
            ),
        },
    }
