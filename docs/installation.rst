Installation
============

The database-creation wizard checks user-entered text for sensitive data with
Presidio. Install the English spaCy model used for name recognition after
installing the project dependencies:

.. code-block:: console

   python -m spacy download en_core_web_sm

The wizard blocks progression if Presidio or this model is unavailable.

