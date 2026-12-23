from django import template

from community.models import CommunityBoard

register = template.Library()


@register.simple_tag
def community_boards():
    """Boards created by the president, for the community menus."""
    return list(CommunityBoard.objects.all())
