pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        skipDefaultCheckout()
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    // Automatically detect subsequent commits pushed to GitHub
    triggers {
        pollSCM('H/2 * * * *')
    }

    environment {
        IMAGE_NAME        = 'group03-smart-agriculture'
        CONTAINER_NAME    = 'group03-smart-agriculture-ci'
        HOST_PORT         = '5003'
        APP_PORT          = '5000'
        MQTT_HOST         = 'mqtt.digi2t.uz'
        MQTT_PORT         = '8883'
        MQTT_USE_TLS      = 'true'
        MQTT_TOPIC_PREFIX = 'group03/#'
        DB_BACKEND        = 'sqlite'
        SQLITE_PATH       = '/tmp/smart_agriculture.db'
        PY_IMAGE          = 'python:3.12-slim'
        PY_FILES          = 'main.py app/__init__.py app/config.py app/models.py app/database.py app/analytics.py app/mqtt_client.py app/charts.py app/routes.py tests/conftest.py tests/test_mqtt_validation.py tests/test_database.py tests/test_analytics.py tests/test_routes_api.py'
    }

    stages {

        stage('1. Checkout') {
            steps {
                checkout scm
                sh 'git log -1 --pretty=format:"%h %an: %s"'
            }
        }

        stage('2. Syntax Validation') {
            steps {
                sh '''
                    CID=$(docker create -w /app -e PYTHONPYCACHEPREFIX=/tmp/pycache $PY_IMAGE \
                          python -m py_compile $PY_FILES)
                    docker cp "$WORKSPACE/." "$CID:/app"

                    set +e
                    docker start -a "$CID"
                    RC=$?
                    docker rm -f "$CID" >/dev/null
                    exit $RC
                '''
            }
        }

        stage('3. Automated Tests') {
            steps {
                sh '''
                    CID=$(docker create -w /app -e MPLBACKEND=Agg $PY_IMAGE sh -c '
                        pip install --no-cache-dir -q -r requirements.txt &&
                        python -m pytest -v -p no:cacheprovider --junitxml=/tmp/test-results.xml
                    ')
                    docker cp "$WORKSPACE/." "$CID:/app"

                    set +e
                    docker start -a "$CID"
                    RC=$?
                    docker cp "$CID:/tmp/test-results.xml" "$WORKSPACE/test-results.xml" 2>/dev/null
                    docker rm -f "$CID" >/dev/null
                    exit $RC
                '''
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: 'test-results.xml'
                }
            }
        }

        stage('4. Build Docker Image') {
            steps {
                sh '''
                    docker build -t $IMAGE_NAME:$BUILD_NUMBER -t $IMAGE_NAME:latest .
                '''
            }
        }

        stage('5. Deploy Container') {
            steps {
                sh '''
                    docker rm -f $CONTAINER_NAME || true

                    docker run -d \
                      --name $CONTAINER_NAME \
                      --restart unless-stopped \
                      -p $HOST_PORT:$APP_PORT \
                      -e MQTT_HOST=$MQTT_HOST \
                      -e MQTT_PORT=$MQTT_PORT \
                      -e MQTT_USE_TLS=$MQTT_USE_TLS \
                      -e MQTT_TOPIC_PREFIX=$MQTT_TOPIC_PREFIX \
                      -e MQTT_CLIENT_ID=$CONTAINER_NAME-$BUILD_NUMBER \
                      -e DB_BACKEND=$DB_BACKEND \
                      -e SQLITE_PATH=$SQLITE_PATH \
                      $IMAGE_NAME:$BUILD_NUMBER
                '''
            }
        }

        stage('6. Verify Availability (HTTP Check)') {
            steps {
                sh '''
                    sleep 3

                    CHECK_HOST="127.0.0.1"
                    if [ -f /.dockerenv ] && getent hosts host.docker.internal >/dev/null 2>&1; then
                        CHECK_HOST="host.docker.internal"
                    fi

                    # Health check must succeed without requiring live MQTT messages
                    curl --fail --silent --show-error \
                      --retry 10 --retry-delay 2 --retry-all-errors \
                      --connect-timeout 5 --max-time 10 \
                      http://$CHECK_HOST:$HOST_PORT/health

                    echo
                    curl --fail --silent --show-error --max-time 10 \
                      http://$CHECK_HOST:$HOST_PORT/ | grep -q "Smart Agriculture"
                    echo "Dashboard HTML OK"

                    STATUS=$(curl --fail --silent --max-time 10 http://$CHECK_HOST:$HOST_PORT/api/status)
                    echo "API Status: $STATUS"
                    echo "$STATUS" | grep -q '"mqtt"'
                '''
            }
        }
    }

    post {
        success {
            echo "Group 3 Smart Agriculture dashboard deployed on port ${HOST_PORT}."
        }
        failure {
            echo 'Pipeline failed. Inspect container logs below:'
            sh '''
                docker ps -a --filter name=$CONTAINER_NAME
                docker logs --tail 50 $CONTAINER_NAME || true
            '''
        }
        always {
            sh 'docker image prune -f >/dev/null 2>&1 || true'
        }
    }
}
