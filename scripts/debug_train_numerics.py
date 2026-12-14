"""Run train_v2 with checks at training boundaries, not every internal HGQ op.

Run from the framework root in train-env:
    python -u scripts/debug_train_numerics.py 2>&1 | tee training-numerics.log

Uses the regular pipeline's data/output paths, including its checkpoint cleanup.
Eager execution is enabled for diagnosis; this is slower than normal training.
"""
import functools
import inspect
from importlib.metadata import version
from pathlib import Path
import runpy
import sys
from unittest.mock import patch


def check_values(value, label, tf):
    """Reject non-finite floating tensors, retaining their semantic label."""
    for index, item in enumerate(tf.nest.flatten(value)):
        if item is None:
            continue
        if isinstance(item, tf.IndexedSlices):
            item = item.values
        tensor = tf.convert_to_tensor(item)
        if tensor.dtype.is_floating:
            tf.debugging.assert_all_finite(tensor, f'{label} [{index}]')


def report_loss_failure(model, inputs, tf):
    """Inspect the already computed batch; never rerun the model forward pass."""
    step = int(model.optimizer.iterations.numpy())
    print(f'LOSS DIAGNOSTIC: optimizer step={step}, training={inputs.get("training")}', flush=True)
    for index, prediction in enumerate(tf.nest.flatten(inputs.get('y_pred'))):
        tensor = tf.convert_to_tensor(prediction)
        print(f'Prediction {index}: shape={tensor.shape}, '
              f'min={tf.reduce_min(tensor).numpy()}, max={tf.reduce_max(tensor).numpy()}', flush=True)
        if tensor.shape.rank is not None and tensor.shape.rank >= 2:
            sums = tf.reduce_sum(tensor, axis=-1)
            zero = tf.equal(sums, 0)
            print(f'Prediction {index}: row_sum_min={tf.reduce_min(sums).numpy()}, '
                  f'row_sum_max={tf.reduce_max(sums).numpy()}, '
                  f'zero_sum_rows={int(tf.reduce_sum(tf.cast(zero, tf.int32)).numpy())}', flush=True)
            print('Zero-sum row examples:', tf.boolean_mask(tensor, zero)[:3].numpy().tolist(), flush=True)
    if model._compile_loss is not None:
        # Re-evaluate only the supervised loss for this failing batch. The run
        # aborts afterwards, so any loss metric update cannot affect training.
        data_loss = model._compile_loss(inputs.get('y'), inputs.get('y_pred'), inputs.get('sample_weight'))
        print('Supervised loss:', None if data_loss is None else tf.convert_to_tensor(data_loss).numpy(), flush=True)
    additional = model.losses
    print('Additional losses:', [tf.convert_to_tensor(value).numpy().tolist() for value in additional], flush=True)
    for layer in model._flatten_layers(include_self=False):
        for index, value in enumerate(layer.losses):
            if not bool(tf.reduce_all(tf.math.is_finite(tf.convert_to_tensor(value))).numpy()):
                print(f'Non-finite additional loss: layer={layer.name}, index={index}', flush=True)


def main():
    import keras
    import tensorflow as tf

    for package in ('tensorflow', 'keras', 'HGQ2', 'wp21-ml-utils', 'wp21-train'):
        print(f'{package}: {version(package)}', flush=True)
    tf.debugging.disable_check_numerics()
    original_compile = keras.Model.compile
    original_loss    = keras.Model.compute_loss
    original_apply   = keras.optimizers.Optimizer.apply_gradients

    @functools.wraps(original_compile)
    def compile_model(self, *args, **kwargs):
        kwargs.update(run_eagerly=True, jit_compile=False)
        return original_compile(self, *args, **kwargs)

    @functools.wraps(original_loss)
    def compute_loss(self, *args, **kwargs):
        inputs = inspect.signature(original_loss).bind(self, *args, **kwargs).arguments
        for name in ('x', 'y', 'y_pred', 'sample_weight'):
            if name in inputs:
                check_values(inputs[name], f'Non-finite {name}', tf)
        loss = original_loss(self, *args, **kwargs)
        try:
            check_values(loss, 'Non-finite total loss (data loss plus regularization)', tf)
        except tf.errors.InvalidArgumentError:
            try:
                report_loss_failure(self, inputs, tf)
            except Exception as diagnostic_error:
                print(f'Additional diagnostic failed: {diagnostic_error}', flush=True)
            raise
        return loss

    @functools.wraps(original_apply)
    def apply_gradients(self, grads_and_vars, *args, **kwargs):
        pairs = list(grads_and_vars)
        step  = int(self.iterations.numpy())
        for grad, variable in pairs:
            name = getattr(variable, 'path', variable.name)
            check_values(variable, f'Non-finite weight before step {step}: {name}', tf)
            check_values(grad, f'Non-finite gradient at step {step}: {name}', tf)
        result = original_apply(self, pairs, *args, **kwargs)
        for _, variable in pairs:
            name = getattr(variable, 'path', variable.name)
            check_values(variable, f'Non-finite weight after step {step}: {name}', tf)
        return result

    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / 'scripts'))
    print('Checking predictions, total loss, gradients and updated weights; eager mode enabled.', flush=True)
    with patch.object(keras.Model, 'compile', compile_model), \
         patch.object(keras.Model, 'compute_loss', compute_loss), \
         patch.object(keras.optimizers.Optimizer, 'apply_gradients', apply_gradients):
        runpy.run_path(str(root / 'scripts/train_v2.py'), run_name='__main__')


if __name__ == '__main__':
    main()
