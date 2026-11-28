from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("feedback", "0008_awaiting_fix"),
    ]

    operations = [
        migrations.AlterField(
            model_name="readermessage",
            name="kind",
            field=models.CharField(
                choices=[("suggestion", "Suggestion"), ("question", "Question"), ("check", "Sentence check"), ("offer", "Offer to review")],
                max_length=10,
            ),
        ),
    ]
