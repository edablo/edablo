# Baserow 2.4.1 with three fixes for larger databases and sorted text rollups (see README.md). Built where it is
# used, from the official image:
#
#   docker build -t baserow-edablo:2.4.1-p4 baserow-patch
#   then BASEROW_IMAGE=baserow-edablo:2.4.1-p4 in .env, and docker compose up -d
#
# The checksums make the build fail on any other Baserow version, instead of patching
# code the fixes were never tested against.
ARG BASEROW_VERSION=2.4.1
FROM baserow/baserow:${BASEROW_VERSION} AS stock

FROM alpine:3.25.0 AS patched
RUN apk add --no-cache patch
WORKDIR /src
COPY --from=stock /baserow/backend/src/baserow/contrib/database/fields/dependencies/update_collector.py backend/src/baserow/contrib/database/fields/dependencies/
COPY --from=stock /baserow/backend/src/baserow/contrib/database/rows/handler.py backend/src/baserow/contrib/database/rows/
COPY --from=stock /baserow/backend/src/baserow/contrib/database/formula/ast/function_defs.py backend/src/baserow/contrib/database/formula/ast/
COPY *.patch /patches/
RUN cd backend/src/baserow/contrib/database \
 && echo "4ebfdc8d8ae4052800b175155e7b03f06f93c0403d5197d6e67d56ba3219b741  fields/dependencies/update_collector.py" | sha256sum -c - \
 && echo "0e9663af79743ad0674fbb29be932594bf8b9547cb87d790115b8e89bc2e5789  rows/handler.py" | sha256sum -c - \
 && echo "5aad4e1d38670e5799377859f8ac4c6a46a72b362d1772fb6dd5da7d9773324d  formula/ast/function_defs.py" | sha256sum -c - \
 && cd /src && for p in /patches/*.patch; do patch -p1 --fuzz=0 < "$p" || exit 1; done \
 && cd backend/src/baserow/contrib/database \
 && echo "b08881778319e05c032f89da470493638d27726ad1bdb2ab32bd9bca0aaa4d23  fields/dependencies/update_collector.py" | sha256sum -c - \
 && echo "847f3b2956a95de53f26ad4af720f7de10cf7fdbbfd43bb28c8848dc62fa0e15  rows/handler.py" | sha256sum -c - \
 && echo "e4c846adfeb3184e7c2d113a87e69b8127257e15447ddf8d7c1443ad13cdeab8  formula/ast/function_defs.py" | sha256sum -c -

FROM baserow/baserow:${BASEROW_VERSION}
COPY --from=patched --chown=9999:9999 /src/backend/src/baserow/contrib/database/ /baserow/backend/src/baserow/contrib/database/
RUN /baserow/venv/bin/python -m py_compile \
      /baserow/backend/src/baserow/contrib/database/fields/dependencies/update_collector.py \
      /baserow/backend/src/baserow/contrib/database/rows/handler.py \
      /baserow/backend/src/baserow/contrib/database/formula/ast/function_defs.py
# The panel and the third patch share a text marker; the build stops if they disagree.
COPY sort_contract.json test_sort_contract.py /tmp/p4/
RUN cd /tmp/p4 && PYTHONPATH=/baserow/backend/src:/baserow/premium/backend/src:/baserow/enterprise/backend/src \
      /baserow/venv/bin/python test_sort_contract.py sort_contract.json && rm -rf /tmp/p4
LABEL edablo.patch="p1 lost update, p2 self-link path, p3 skip empty link paths on create, p4 sorted join"
