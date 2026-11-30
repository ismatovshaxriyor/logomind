"""Project-wide pagination: ``?page=N``, 20 per page (docs/contract/README.md).

There is deliberately no client-controlled page size.
"""

from rest_framework.pagination import PageNumberPagination


class DefaultPagination(PageNumberPagination):
    page_size = 20
    invalid_page_message = "Sahifa topilmadi."
