from django.http import Http404
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from habits.models import MONTH
from summaries.emails import KIND_2_FIELD, read_unsubscribe_token
from summaries.stats import QUARTER


@csrf_exempt  # the token in the link is the proof; mail apps unsubscribe with a bare POST (RFC 8058)
def unsubscribe(request, token):
    """Switches off one kind of summary for the user in the link, signed in or not. A GET only asks, so a link
    scanner opening the email doesn't unsubscribe anybody."""
    found = read_unsubscribe_token(token)
    if found is None:
        raise Http404
    user, kind = found
    is_done = request.method == 'POST'
    if is_done:
        setattr(user, KIND_2_FIELD[kind], False)
        user.save(update_fields=[KIND_2_FIELD[kind]])
    return render(request, 'summaries/unsubscribe.html', {
        'is_done': is_done,
        'is_month': kind == MONTH,
        'is_quarter': kind == QUARTER,
    })
