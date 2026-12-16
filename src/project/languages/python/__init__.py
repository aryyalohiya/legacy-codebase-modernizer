"""Python language support. Importing this package registers the Python detector and analyzer."""

from project.languages.python import analyzer, detector  # noqa: F401  (each registers itself)
