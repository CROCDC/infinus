pipeline {
  agent any

  // The Pi asks GitHub for new commits on main instead of GitHub calling the
  // Pi: the repository is public, so this needs no credential on either side,
  // and a merge is picked up within a couple of minutes.
  triggers {
    pollSCM('H/2 * * * *')
  }

  options {
    disableConcurrentBuilds()
  }

  environment {
    COMPOSE_FILE = 'docker-compose.yml'
    // Named rather than --rm so the renders can be copied out after it exits.
    TEST_CONTAINER = 'infinus-tests'
  }

  stages {
    stage('Parse Commit Message') {
      steps {
        script {
          def commitMessage = sh(returnStdout: true, script: "git log -1 --pretty=%B").trim()
          env.FORCE_REBUILD = commitMessage.contains("FORCE_REBUILD") ? "true" : "false"
          env.FULL_CLEAN    = commitMessage.contains("FULL_CLEAN")    ? "true" : "false"
        }
      }
    }

    // Reclaims disk without touching what is serving: taking the app down here
    // would leave the site off for the length of a build that may not pass its
    // tests. FORCE_REBUILD's --no-cache is what actually forces a rebuild, and
    // the deploy stage removes orphans when it recreates the service.
    stage('Clean') {
      when {
        expression { return env.FULL_CLEAN == "true" }
      }
      steps {
        sh "docker builder prune -f || true"
        sh "docker image prune -f || true"
      }
    }

    stage('Build') {
      steps {
        script {
          def buildCmd = "docker compose -f ${COMPOSE_FILE} build --build-arg GIT_SHA=${env.GIT_COMMIT}"
          if (env.FORCE_REBUILD == "true") {
            buildCmd += " --no-cache"
          }
          sh buildCmd
        }
      }
    }

    // The gate runs on the image that is about to ship, before anything is
    // deployed: a failure here has to leave the running site alone. The
    // container is a throwaway off that image and shares nothing with
    // production — no ports, no database volume, no secrets. What it runs, and
    // why each suite is in it, lives in scripts/gate.sh, which the Gate
    // workflow also runs on every pull request.
    stage('Tests') {
      steps {
        sh """
          docker rm -f ${TEST_CONTAINER} || true
          IMAGE=\$(docker compose -f ${COMPOSE_FILE} config --images | head -1)
          docker run --name ${TEST_CONTAINER} "\$IMAGE" sh scripts/gate.sh
        """
      }
      post {
        always {
          // Trailing /. so the renders land in tests/screenshots/ itself; without
          // it docker cp nests them a directory deeper on every build.
          sh "docker cp ${TEST_CONTAINER}:/app/tests/screenshots/. tests/screenshots/ || true"
          sh "docker rm -f ${TEST_CONTAINER} || true"
          archiveArtifacts artifacts: 'tests/screenshots/**/*.png', allowEmptyArchive: true
        }
      }
    }

    stage('Deploy') {
      steps {
        script {
          def projectId = params.INFISICAL_PROJECT_ID?.trim()
          def upCmd = "docker compose -f ${COMPOSE_FILE} up -d --remove-orphans"
          if (projectId) {
            withCredentials([
              string(credentialsId: 'infisical-client-id',     variable: 'INFISICAL_CLIENT_ID'),
              string(credentialsId: 'infisical-client-secret', variable: 'INFISICAL_CLIENT_SECRET')
            ]) {
              sh """
                INFISICAL_TOKEN=\$(INFISICAL_DISABLE_UPDATE_CHECK=true \
                  infisical login --method=universal-auth \
                    --client-id="\$INFISICAL_CLIENT_ID" \
                    --client-secret="\$INFISICAL_CLIENT_SECRET" \
                    --domain=https://infisical.nexttech.com.ar \
                    --plain --silent)
                INFISICAL_DISABLE_UPDATE_CHECK=true \
                INFISICAL_TOKEN="\$INFISICAL_TOKEN" \
                infisical run --env prod --projectId ${projectId} \
                  --domain=https://infisical.nexttech.com.ar \
                  -- ${upCmd}
              """
            }
          } else {
            sh upCmd
          }
        }
      }
    }
  }
}
