from django.db import migrations

# German and Dutch search: the German and Dutch Snowball stemmers with accents
# removed first, as 0010_russian_search does for Russian. unaccent folds ä ö ü
# to a o u and ß to ss, and ë ï to e i, in the index and in queries alike, so
# "Brüder" finds "bruder" and "Israël" finds "Israel". translation/search.py
# CONFIGS maps "de" and "nl" to them.
CREATE = ("CREATE TEXT SEARCH CONFIGURATION owb_german (COPY = german);"
          "ALTER TEXT SEARCH CONFIGURATION owb_german"
          " ALTER MAPPING FOR hword, hword_part, word WITH unaccent, german_stem;"
          "CREATE TEXT SEARCH CONFIGURATION owb_dutch (COPY = dutch);"
          "ALTER TEXT SEARCH CONFIGURATION owb_dutch"
          " ALTER MAPPING FOR hword, hword_part, word WITH unaccent, dutch_stem;")
DROP = ("DROP TEXT SEARCH CONFIGURATION IF EXISTS owb_german;"
        "DROP TEXT SEARCH CONFIGURATION IF EXISTS owb_dutch;")


class Migration(migrations.Migration):

    dependencies = [
        ("translation", "0022_change_language_indexes"),
    ]

    operations = [
        migrations.RunSQL(CREATE, DROP),
    ]
