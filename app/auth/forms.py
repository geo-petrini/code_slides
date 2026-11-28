from flask_wtf import FlaskForm
from wtforms.fields import EmailField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError

from ..models import User


class LoginForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("Accedi")


class RegistrationForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(),
            Length(
                min=8,
                max=128,
                message="La password deve avere almeno 8 caratteri.",
            ),
        ],
    )
    confirm = PasswordField(
        "Conferma password",
        validators=[DataRequired(), EqualTo("password", message="Le password non coincidono.")],
    )
    submit = SubmitField("Registrati")

    def validate_email(self, field):
        email = field.data.strip().lower()
        if User.query.filter_by(email=email).first() is not None:
            raise ValidationError("Esiste già un account con questa email.")
