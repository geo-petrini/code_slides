from flask_wtf import FlaskForm
from wtforms.fields import StringField, SubmitField, TextAreaField
from wtforms.validators import Length, Optional


class ProfileForm(FlaskForm):
    display_name = StringField(
        "Nome visualizzato", validators=[Optional(), Length(max=80)]
    )
    bio = TextAreaField("Biografia", validators=[Optional(), Length(max=500)])
    submit = SubmitField("Salva profilo")
