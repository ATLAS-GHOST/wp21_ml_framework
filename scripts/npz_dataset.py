import numpy as np
import tensorflow as tf

from wp21_ml_utils.data import BaseDataset


class NpzDataset(BaseDataset):
    """
    Dataset loader for NumPy ``.npz`` files.

    The files are expected to contain arrays named ``X`` and ``y``.
    The input tensor name is configurable so the dataset can be used
    with different ML Utils model input names.
    """

    def __init__(
        self,
        train_path,
        val_path,
        test_path=None,
        input_name="input",
        shuffle=True,
        seed=42,
    ):
        """
        Parameters
        ----------
        train_path : str
            Path to the training ``.npz`` file.
        val_path : str
            Path to the validation ``.npz`` file.
        test_path : str, optional
            Path to the test ``.npz`` file.
        input_name : str
            Name of the model input node.
        shuffle : bool
            Whether to shuffle the training dataset.
        seed : int
            Random seed used for shuffling.
        """
        self.train_path = train_path
        self.val_path = val_path
        self.test_path = test_path
        self.input_name = input_name
        self.shuffle = shuffle
        self.seed = seed

    @staticmethod
    def _load(path):
        """
        Load feature and target arrays from an ``.npz`` file.
        """
        with np.load(path, allow_pickle=False) as data:
            return data["X"], data["y"]

    def prepare_datasets(self):
        """
        Build the training and validation TensorFlow datasets.

        Returns
        -------
        tuple
            Training and validation ``tf.data.Dataset`` objects.
        """
        x_train, y_train = self._load(self.train_path)
        x_val, y_val = self._load(self.val_path)

        train_ds = tf.data.Dataset.from_tensor_slices(
            ({self.input_name: x_train}, y_train)
        )

        val_ds = tf.data.Dataset.from_tensor_slices(
            ({self.input_name: x_val}, y_val)
        )

        if self.shuffle:
            train_ds = train_ds.shuffle(
                len(x_train),
                seed=self.seed,
            )

        return train_ds, val_ds

    def get_test_dataset(self):
        """
        Build the test TensorFlow dataset.

        Returns
        -------
        tf.data.Dataset
            Test dataset.

        Raises
        ------
        ValueError
            If no test path was provided.
        """
        if self.test_path is None:
            raise ValueError("No test_path was provided.")

        x_test, y_test = self._load(self.test_path)

        return tf.data.Dataset.from_tensor_slices(
            ({self.input_name: x_test}, y_test)
        )

    def get_train_array(self):
        """
        Return the raw training inputs as a NumPy array.

        Used for HGQ activation-range tracing, which slices the data
        directly and therefore requires an array, not a dict.
        """
        x_train, _ = self._load(self.train_path)
        return x_train