PROJECT_ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))..)
include $(PROJECT_ROOT)/colors.mk

# ENV VARIABLE

GO_BIN_DIR := $(shell go env GOPATH 2>/dev/null)/bin
export PATH := $(GO_BIN_DIR):$(PATH)

.PHONY: run-workload
run-workload:
	@$(PRINTF_CMD) "$(call log_action,Start App ($(NAME) | $(ENV)))"
	@for workload in $(WORKLOAD); do \
		$(PRINTF_CMD) "$(call log_action,Start App [$${workload}] ($(NAME) | $(ENV)))"; \
		WORKLOAD=$${workload} ENV=$(ENV) SLUG=$(SLUG) VERSION=$$(cat $${workload}/VERSION) docker compose -p $(NAME)_workload_$${workload} --env-file $${workload}/env/$(ENV).env -f $${workload}/docker-compose.yaml up --build -d; \
	done
	@$(PRINTF_CMD) "$(call log_action_end,App started successfully)"

.PHONY: stop-workload
stop-workload:
	@$(PRINTF_CMD) "$(call log_action,Stop App ($(NAME) | $(ENV)))"
	@for workload in $(WORKLOAD); do \
		$(PRINTF_CMD) "$(call log_action,Stop App [$${workload}] ($(NAME) | $(ENV)))"; \
		WORKLOAD=$${workload} ENV=$(ENV) SLUG=$(SLUG) VERSION=$(cat "$${workload}/VERSION") docker compose -p $(NAME)_workload_$${workload} --env-file $${workload}/env/$(ENV).env -f $${workload}/docker-compose.yaml down; \
	done
	@$(PRINTF_CMD) "$(call log_action_end,App stopped successfully)"