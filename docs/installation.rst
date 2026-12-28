Installation
============

The database-creation wizard performs a local, name-only check on user-entered
text with spaCy. Install the project dependencies and the German spaCy pipeline
before starting the application:

.. code-block:: console

   python -m spacy download de_core_news_sm

The wizard blocks progression only when a personal name is detected. If the
local German model cannot be loaded, it warns the user and logs the spaCy/model
requirement, but does not block wizard progression.

