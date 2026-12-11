# The image of the local development environment (docker-compose.yml): the image of the Celaut
# service (.service/Dockerfile, unchanged: same Blender 5.1.2, same Python and libraries) plus
# the tools of development. docker-compose.yml passes that image as the build context "celaut".
# The code is not copied here: compose mounts the repository on /src.
FROM celaut
RUN pip install --no-cache-dir grpcio-tools==1.76.0 pytest==8.3.3
COPY ./dev/entrypoint.sh /usr/local/bin/ba-dev
RUN sed -i 's/\r$//' /usr/local/bin/ba-dev && chmod 0755 /usr/local/bin/ba-dev
ENV REPO_DIR=/src BLENDER_BIN=/opt/blender/blender PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PYTEST_ADDOPTS="-p no:cacheprovider" LANG=C.UTF-8
WORKDIR /src
ENTRYPOINT ["/usr/local/bin/ba-dev"]
CMD ["python3", "dev/reload.py", "service", "blender", "--", "python3", "-m", "app.main"]
