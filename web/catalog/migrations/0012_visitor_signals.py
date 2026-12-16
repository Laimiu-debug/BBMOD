from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('catalog', '0011_suggestion_replies')]

    operations = [
        migrations.CreateModel(
            name='TrafficDay',
            fields=[
                ('day', models.DateField(primary_key=True, serialize=False)),
                ('first_report', models.DateTimeField()),
                ('browsers', models.PositiveBigIntegerField(default=0)),
                ('engaged', models.PositiveBigIntegerField(default=0)),
                ('views', models.PositiveBigIntegerField(default=0)),
                ('crawlers', models.PositiveBigIntegerField(default=0)),
                ('automated', models.PositiveBigIntegerField(default=0)),
            ],
        ),
        migrations.CreateModel(
            name='VisitorSignal',
            fields=[
                ('visitor', models.OneToOneField(on_delete=models.CASCADE, primary_key=True,
                    related_name='signal', serialize=False, to='catalog.sitevisitor')),
                ('day', models.DateField()),
                ('interacted', models.BooleanField(default=False)),
            ],
        ),
    ]
