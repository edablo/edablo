# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/mail_texts.py -- T2559: the words of the invitation and password-reset mails
# in the five interface languages. Words only; backend/mailer.py builds and sends.
#
# The server does not store anybody's interface language (the browser does), so it
# comes with the request: the inviter's panel for an invitation, the page that asked
# for a reset. Anything outside LANGS -- including nothing at all -- means English.
#
# The terms follow the pages behind the link (locales/<lng>/common.json, setPassword).

LANGS = ("en", "pl", "de", "es", "it")
DEFAULT_LANG = "en"


def mail_lang(value) -> str:
    """The language of a mail: one of LANGS, whatever the request carried."""
    v = str(value or "").strip().lower()
    return v if v in LANGS else DEFAULT_LANG


# Placeholders: {ws} = the company's name, {url} = the one-time link, {what} = the
# sentence(s) chosen above it. "_ws" keys are used when the company has a name.
TEXTS = {
    "en": {
        "fallback_link": "If the button does not work, paste this link into your browser:",
        "one_time": "The link is valid for 72 hours and can be used once. If you did not expect this e-mail, you can ignore it.",
        "valid": "The link is valid for 72 hours and can be used once.",
        "invite_subject": "Your edablo account — set your password",
        "invite_subject_ws": "Your edablo account for {ws} — set your password",
        "invite_title": "Welcome to edablo",
        "created": "An account has been created for you.",
        "created_ws": "An account has been created for you for {ws}.",
        "what_owner": "edablo is a panel you build for your own data. After choosing a password you will land on a short setup screen with three ways to begin.",
        "what_member": "edablo is the panel your team uses for its work. After choosing a password you will see the pages prepared for your role.",
        "what_member_ws": "edablo is the panel {ws} uses for its work. After choosing a password you will see the pages prepared for your role.",
        "activate": "Set your password to activate it and sign in.",
        "invite_button": "Set your password",
        "invite_link_line": "Set your password: {url}",
        "reset_subject": "Reset your edablo password",
        "reset_subject_ws": "Reset your edablo password for {ws}",
        "reset_title": "Reset your password",
        "reset_lead": "We received a request to reset the password for this account. Choose a new password using the link below.",
        "reset_lead_text": "We received a request to reset the password for this account.",
        "reset_button": "Choose a new password",
        "reset_link_line": "Choose a new password: {url}",
        "reset_foot_text": "The link is valid for 72 hours and can be used once. If you did not request it, you can ignore this e-mail.",
    },
    "pl": {
        "fallback_link": "Jeśli przycisk nie działa, wklej ten link w przeglądarce:",
        "one_time": "Link jest ważny 72 godziny i działa tylko raz. Jeśli ta wiadomość Cię zaskoczyła, możesz ją zignorować.",
        "valid": "Link jest ważny 72 godziny i działa tylko raz.",
        "invite_subject": "Twoje konto edablo — ustaw hasło",
        "invite_subject_ws": "Twoje konto edablo dla {ws} — ustaw hasło",
        "invite_title": "Witaj w edablo",
        "created": "Utworzyliśmy dla Ciebie konto.",
        "created_ws": "Utworzyliśmy Ci konto dla {ws}.",
        "what_owner": "edablo to panel, który budujesz pod własne dane. Po wybraniu hasła zobaczysz krótki ekran konfiguracji z trzema sposobami na start.",
        "what_member": "edablo to panel, którego Twój zespół używa do pracy. Po wybraniu hasła zobaczysz strony przygotowane dla Twojej roli.",
        "what_member_ws": "edablo to panel, którego {ws} używa do pracy. Po wybraniu hasła zobaczysz strony przygotowane dla Twojej roli.",
        "activate": "Ustaw hasło, aby aktywować konto i się zalogować.",
        "invite_button": "Ustaw hasło",
        "invite_link_line": "Ustaw hasło: {url}",
        "reset_subject": "Zresetuj hasło do edablo",
        "reset_subject_ws": "Zresetuj hasło do edablo dla {ws}",
        "reset_title": "Zresetuj hasło",
        "reset_lead": "Otrzymaliśmy prośbę o zresetowanie hasła do tego konta. Wybierz nowe hasło, korzystając z linku poniżej.",
        "reset_lead_text": "Otrzymaliśmy prośbę o zresetowanie hasła do tego konta.",
        "reset_button": "Ustaw nowe hasło",
        "reset_link_line": "Ustaw nowe hasło: {url}",
        "reset_foot_text": "Link jest ważny 72 godziny i działa tylko raz. Jeśli to nie Twoja prośba, możesz zignorować tę wiadomość.",
    },
    "de": {
        "fallback_link": "Falls die Schaltfläche nicht funktioniert, fügen Sie diesen Link in Ihren Browser ein:",
        "one_time": "Der Link ist 72 Stunden gültig und kann nur einmal verwendet werden. Falls Sie diese E-Mail nicht erwartet haben, können Sie sie ignorieren.",
        "valid": "Der Link ist 72 Stunden gültig und kann nur einmal verwendet werden.",
        "invite_subject": "Ihr edablo-Konto — Passwort festlegen",
        "invite_subject_ws": "Ihr edablo-Konto für {ws} — Passwort festlegen",
        "invite_title": "Willkommen bei edablo",
        "created": "Für Sie wurde ein Konto angelegt.",
        "created_ws": "Sie haben jetzt ein Konto für {ws}.",
        "what_owner": "edablo ist ein Panel, das Sie für Ihre eigenen Daten aufbauen. Nachdem Sie ein Passwort gewählt haben, sehen Sie eine kurze Einrichtungsseite mit drei Möglichkeiten für den Einstieg.",
        "what_member": "edablo ist das Panel, mit dem Ihr Team arbeitet. Nachdem Sie ein Passwort gewählt haben, sehen Sie die für Ihre Rolle vorbereiteten Seiten.",
        "what_member_ws": "edablo ist das Panel, mit dem {ws} arbeitet. Nachdem Sie ein Passwort gewählt haben, sehen Sie die für Ihre Rolle vorbereiteten Seiten.",
        "activate": "Legen Sie Ihr Passwort fest, um das Konto zu aktivieren und sich anzumelden.",
        "invite_button": "Passwort festlegen",
        "invite_link_line": "Passwort festlegen: {url}",
        "reset_subject": "Ihr edablo-Passwort zurücksetzen",
        "reset_subject_ws": "Ihr edablo-Passwort für {ws} zurücksetzen",
        "reset_title": "Passwort zurücksetzen",
        "reset_lead": "Wir haben eine Anfrage erhalten, das Passwort für dieses Konto zurückzusetzen. Wählen Sie über den folgenden Link ein neues Passwort.",
        "reset_lead_text": "Wir haben eine Anfrage erhalten, das Passwort für dieses Konto zurückzusetzen.",
        "reset_button": "Neues Passwort festlegen",
        "reset_link_line": "Neues Passwort festlegen: {url}",
        "reset_foot_text": "Der Link ist 72 Stunden gültig und kann nur einmal verwendet werden. Falls Sie das nicht angefordert haben, können Sie diese E-Mail ignorieren.",
    },
    "es": {
        "fallback_link": "Si el botón no funciona, pega este enlace en tu navegador:",
        "one_time": "El enlace es válido durante 72 horas y solo se puede usar una vez. Si no esperabas este correo, puedes ignorarlo.",
        "valid": "El enlace es válido durante 72 horas y solo se puede usar una vez.",
        "invite_subject": "Tu cuenta de edablo: establece tu contraseña",
        "invite_subject_ws": "Tu cuenta de edablo en {ws}: establece tu contraseña",
        "invite_title": "Te damos la bienvenida a edablo",
        "created": "Se ha creado una cuenta para ti.",
        "created_ws": "Se ha creado una cuenta para ti en {ws}.",
        "what_owner": "edablo es un panel que construyes para tus propios datos. Cuando elijas una contraseña, verás una breve pantalla de configuración con tres formas de empezar.",
        "what_member": "edablo es el panel con el que trabaja tu equipo. Cuando elijas una contraseña, verás las páginas preparadas para tu rol.",
        "what_member_ws": "edablo es el panel con el que trabaja {ws}. Cuando elijas una contraseña, verás las páginas preparadas para tu rol.",
        "activate": "Establece tu contraseña para activar la cuenta e iniciar sesión.",
        "invite_button": "Establecer contraseña",
        "invite_link_line": "Establece tu contraseña: {url}",
        "reset_subject": "Restablece tu contraseña de edablo",
        "reset_subject_ws": "Restablece tu contraseña de edablo en {ws}",
        "reset_title": "Restablece tu contraseña",
        "reset_lead": "Hemos recibido una solicitud para restablecer la contraseña de esta cuenta. Elige una nueva contraseña con el enlace de abajo.",
        "reset_lead_text": "Hemos recibido una solicitud para restablecer la contraseña de esta cuenta.",
        "reset_button": "Elegir nueva contraseña",
        "reset_link_line": "Elige una nueva contraseña: {url}",
        "reset_foot_text": "El enlace es válido durante 72 horas y solo se puede usar una vez. Si no lo has solicitado, puedes ignorar este correo.",
    },
    "it": {
        "fallback_link": "Se il pulsante non funziona, incolla questo link nel browser:",
        "one_time": "Il link è valido per 72 ore e si può usare una sola volta. Se non ti aspettavi questa e-mail, puoi ignorarla.",
        "valid": "Il link è valido per 72 ore e si può usare una sola volta.",
        "invite_subject": "Il tuo account edablo — imposta la password",
        "invite_subject_ws": "Il tuo account edablo per {ws} — imposta la password",
        "invite_title": "Ti diamo il benvenuto in edablo",
        "created": "È stato creato un account per te.",
        "created_ws": "Ti è stato creato un account per {ws}.",
        "what_owner": "edablo è un pannello che costruisci per i tuoi dati. Dopo aver scelto una password vedrai una breve schermata di configurazione con tre modi per iniziare.",
        "what_member": "edablo è il pannello con cui lavora il tuo team. Dopo aver scelto una password vedrai le pagine preparate per il tuo ruolo.",
        "what_member_ws": "edablo è il pannello con cui lavora {ws}. Dopo aver scelto una password vedrai le pagine preparate per il tuo ruolo.",
        "activate": "Imposta la password per attivare l'account e accedere.",
        "invite_button": "Imposta la password",
        "invite_link_line": "Imposta la password: {url}",
        "reset_subject": "Reimposta la password di edablo",
        "reset_subject_ws": "Reimposta la password di edablo per {ws}",
        "reset_title": "Reimposta la password",
        "reset_lead": "Abbiamo ricevuto una richiesta di reimpostare la password di questo account. Scegli una nuova password con il link qui sotto.",
        "reset_lead_text": "Abbiamo ricevuto una richiesta di reimpostare la password di questo account.",
        "reset_button": "Scegli una nuova password",
        "reset_link_line": "Scegli una nuova password: {url}",
        "reset_foot_text": "Il link è valido per 72 ore e si può usare una sola volta. Se non l'hai richiesto, puoi ignorare questa e-mail.",
    },
}
