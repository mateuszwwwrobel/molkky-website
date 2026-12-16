import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("rankings", "0007_scores_to_players")]

    operations = [
        migrations.AlterUniqueTogether(name="rankingscore", unique_together=set()),
        migrations.RemoveField(model_name="rankingscore", name="entry"),
        migrations.AlterField(
            model_name="rankingscore",
            name="player",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="ranking_scores",
                to="players.player",
                verbose_name="player",
            ),
        ),
        migrations.AlterUniqueTogether(name="rankingscore", unique_together={("player", "column")}),
    ]
