# Claude Code 2.1.352 账号隔离与 key 核对记录

核对日期：2026-12-18。对象：本机 Claude Code 2.1.352 原生二进制、`docs/claude-json-keys.csv`、`ccacc`、`~/.claude.json` 以及 `~/.claude/accounts/` 下的三份账号备份（cg-id2、cg-us2、emocode）。

## 核对结论

- `uv run --no-project python scripts/check_claude_json_keys.py` 通过：CSV 与 ccacc 的 `ACCOUNT_KEYS` / `DROPPED_KEYS` / `reset_account_state` 一致，共 145 个 key；当前 `~/.claude.json` 里的 82 个 key 全部在表内，没有发现表外新 key。
- 三份账号备份都只包含账号作用域的 key，没有公用 key（`shared`）或跨账号 key（`dropped`），也没有出现别的账号的 UUID。
- 三份 `.credentials` 都只含 `claudeAiOauth`，字段一致：`accessToken`、`refreshToken`、`expiresAt`、`refreshTokenExpiresAt`、`accountUuid`、`organizationUuid`、`scopes`、`subscriptionType`、`subscriptionTypeSource`、`rateLimitTier`，和当前 Keychain 一致。Keychain 里的 `mcpOAuth`（MCP 服务器登录）按设计属于公用数据，不进账号备份。
- 每份备份的 `oauthAccount.accountUuid` / `organizationUuid` 都与同账号 `.credentials` 里的值一致。`trainingConsentSettledAt`（仅 cg-us2 有一条）只含本账号的条目。
- 当前活跃账号 cg-us2 的备份快照停在 2026-12-16，比当前 live 配置少 5 个账号 key：`cachedArtifactRoster`、`githubRepoPaths`、`groveChoiceSeenAt`、`promptQueueUseCount`、`sonnet46PickMoveDone`。这是快照落后，不是漏备份；下次 `ccacc use`、`ccacc save cg-us2` 或 `ccacc export` 会先刷新它。

### 三份备份概况

| 账号 | 备份 JSON key 数 | 身份与凭据一致 | 混入公用/跨账号 key | 备注 |
| --- | --- | --- | --- | --- |
| cg-id2 | 53 | 是 | 无 | 有该账号独有的 `hasSeenAutoDefaultNudge`、`managedSettingsNoticeSeenOrg`、`promptQueueUseCount`、`tipsHistoryByCommand` |
| cg-us2（活跃） | 52 | 是 | 无 | 比 live 少上面列的 5 个账号 key |
| emocode | 49 | 是 | 无 | 有该账号独有的 `managedSettingsNoticeSeenOrg` |

### 2.1.352 二进制与遗留 key

把表中 145 个 key 逐个在 2.1.352 二进制里查找，128 个仍存在，17 个已不再出现：

`anonymousId`、`cachedStatsigGates`、`s1mAccessCache`、`overageCreditGrantCache`、`hasVisitedExtraUsage`、`overageCreditUpsellSeenCount`、`promoStartupSeenCount`、`hasShownOpus45Notice`、`autoPermissionsNotificationCount`、`ideHintShownCount`、`opusProMigrationTimestamp`、`toolUsage`、`feedbackDraftsTurnOffPromptDeclines`、`effortCalloutV2Dismissed`、`opusProMigrationComplete`、`sonnet1m45MigrationComplete`、`companionMuted`。

其中 7 个仍留在当前 live 配置中（`anonymousId`、`autoPermissionsNotificationCount`、`companionMuted`、`ideHintShownCount`、`opusProMigrationComplete`、`opusProMigrationTimestamp`、`sonnet1m45MigrationComplete`），但 2.1.352 已不读写它们。ccacc 保留这些 key 的兼容处理不影响隔离。

2.1.352 更新日志中与多账号相关的变化：

- 修复 Claude Desktop 会话覆盖 `~/.claude.json` 中当前登录账号的问题。
- 修复同一台机器登录多个账号时 claude.ai 同步插件互相覆盖的问题；同步插件按 `<组织 UUID>_<账号 UUID>` 分目录存放，ccacc 1.3.4 的 `.switch-data` 逻辑按同样前缀隔离。
- 同步技能仍由 ccacc 在 `use` / `new` 时清除，并在切换或 `new` 时把 `~/.claude/settings.json` 的 `syncClaudeAiSkills` 置为 `false`。

核对时 live 状态还看到：`~/.claude/skills/synced` 已被 Claude 重新建出 cg-us2 目录，`settings.json` 中还没有 `syncClaudeAiSkills: false`（文件停在 12 月 16 日）；`~/.claude/plugins/synced` 同时存在 cg-id2 与 cg-us2 两个目录，`.switch-data` 目录尚未出现，说明 1.3.4 安装后还没有做过真正的 `use` / `new`。下次切换会自动按上述规则处理。

## 隔离规则

- **跟账号**：存进账号备份，切换时恢复；`new` 按表删除、清零或重置。
- **丢弃**：不备份，切换或 `new` 时从 live 配置删除，避免账号间串数据。
- **公用**：本机所有账号共用，切换时保持不动。

设备相关的值（`userID`、`machineID`、`anonymousId`、`firstStartTime`、`projects`、`githubRepoPaths` 等）按「设备相关信息和账号走」的原则归入**跟账号**。真正只属于本机的安装/更新/迁移状态、偏好设置、插件市场和 `mcpServers` 属于**公用**。

## 全部 key 的用途与处理

### 身份（identity）

| key | 处理 | 用途 |
| --- | --- | --- |
| `userID` | 跟账号 | 随机 64 位十六进制用户 ID；`new` 重新生成 |
| `userId`、`user_id` | 跟账号 | `userID` 的另外两种拼法（cccleaner 也认）；`new` 删除 |
| `anonymousId` | 跟账号 | 匿名遥测 ID（`claudecode.v1.<uuid>`）；`new` 重新生成 |
| `machineID` | 跟账号 | 随机 64 位十六进制机器 ID；`new` 重新生成 |
| `oauthAccount` | 跟账号 | 登录账号信息：账号/组织 UUID、邮箱、计费类型、引导标记等 |

### 账号缓存（account cache）

| key | 处理 | 用途 |
| --- | --- | --- |
| `chromeExtension` | 跟账号 | Claude in Chrome 扩展配对状态 |
| `cachedChromeExtensionInstalled` | 跟账号 | 是否检测到 Chrome 扩展 |
| `cachedChangelog` | 跟账号 | 缓存的版本更新说明 |
| `changelogLastFetched` | 跟账号 | 上次拉取更新说明的时间；`new` 归零 |
| `metricsStatusCache` | 跟账号 | 组织是否开启指标上报 |
| `clientDataCache` | 跟账号 | 服务端下发的客户端数据 |
| `clientDataCacheSlots` | 跟账号 | 服务端客户端数据的分槽缓存 |
| `cachedArtifactRoster` | 跟账号 | 账号已发布的 Artifacts 列表 |
| `claudeAiMcpEverConnected` | 跟账号 | 曾连接过的 claude.ai 连接器 |
| `githubWebConnectionStatusCache` | 跟账号 | 网页会话的 GitHub 连接状态 |
| `hasRemoteEnvironment` | 跟账号 | 账号是否有远程环境 |
| `bridgeOauthDeadExpiresAt` | 跟账号 | Remote Control 桥接登录失败的退避截止时间 |
| `bridgeOauthDeadFailCount` | 跟账号 | Remote Control 桥接登录失败次数 |
| `replBridgePlaceholders` | 跟账号 | Remote Control 桥接占位记录 |
| `autoCompactWindowsCache` | 跟账号 | 自动压缩上下文窗口大小缓存 |

### 引导（onboarding）

| key | 处理 | 用途 |
| --- | --- | --- |
| `hasCompletedOnboarding` | 跟账号 | 是否完成首次引导；`new` 置 false 让引导重跑 |
| `lastOnboardingVersion` | 跟账号 | 最后一次跑引导的 Claude Code 版本 |

### 安装历史（install history）

| key | 处理 | 用途 |
| --- | --- | --- |
| `firstStartTime` | 跟账号 | 首次启动时间 |
| `firstStartVersion` | 跟账号 | 首次启动时的版本 |
| `claudeCodeFirstTokenDate` | 跟账号 | 首次模型响应时间；`new` 设为当前时间 |

### 提示与通知状态（notice state）

| key | 处理 | 用途 |
| --- | --- | --- |
| `lastReleaseNotesSeen` | 跟账号 | 最后展示过的更新说明版本 |
| `passesUpsellSeenCount` | 跟账号 | 访客通行证推广展示次数 |
| `passesLastSeenRemaining` | 跟账号 | 最后展示时剩多少次访客通行证 |
| `hasVisitedPasses` | 跟账号 | 是否打开过访客通行证页面 |
| `hasVisitedExtraUsage` | 跟账号 | 是否打开过额外用量页面 |
| `subscriptionNoticeCount` | 跟账号 | 订阅提示展示次数 |
| `overageCreditUpsellSeenCount` | 跟账号 | 超额信用推广展示次数 |
| `fotwUpsellFulfilled` | 跟账号 | 是否参与过某个推广 |
| `autoModeClassifierBillingNoticeAcknowledgedAt` | 跟账号 | 自动模式分类器计费提示确认时间 |
| `autoDefaultNoticeOnAccount` | 跟账号 | 自动模式默认提示针对的账号 |
| `hasSeenAutoDefaultNotice` | 跟账号 | 是否看过自动模式默认提示 |
| `hasSeenAutoDefaultNudge` | 跟账号 | 是否看过自动模式默认引导 |
| `fullscreenUpsellSeenCount` | 跟账号 | 全屏模式推广展示次数 |
| `remoteControlUpsellSeenCount` | 跟账号 | Remote Control 推广展示次数 |
| `promoStartupSeenCount` | 跟账号 | 启动时推广展示次数 |
| `promoStartupStatusCache` | 跟账号 | 启动推广资格缓存 |
| `announcementImpressions` | 跟账号 | 各公告的展示次数 |
| `seenNotifications` | 跟账号 | 已经展示过的一次性通知 |
| `opus1mMergeNoticeSeenCount` | 跟账号 | 模型变更提示展示次数 |
| `voiceNoticeSeenCount` | 跟账号 | 语音模式提示展示次数 |
| `hasShownOpus45Notice` | 跟账号 | 是否展示过 Opus 4.5 提示 |
| `fable51OrgPickMoveDone` | 跟账号 | 该账号的组织模型选择迁移是否完成 |
| `managedSettingsNoticeSeenOrg` | 跟账号 | 已展示过受管设置提示的组织 UUID |
| `mcpNeedsAuthNoticed` | 跟账号 | 已标记为需要重新登录的 MCP 服务器 |
| `rcLongTurnNudgeSeenCount` | 跟账号 | 长时间对话后 Remote Control 提醒次数 |
| `rcLongTurnNudgeSeenKey` | 跟账号 | 最后一次 Remote Control 长时间提醒的标识 |

### 功能开关缓存（feature flags）

| key | 处理 | 用途 |
| --- | --- | --- |
| `cachedStatsigGates` | 跟账号 | 按账号求值后的 Statsig 功能开关 |
| `cachedDynamicConfigs` | 跟账号 | 按账号求值后的 Statsig 动态配置 |
| `cachedGrowthBookFeatures` | 跟账号 | GrowthBook 功能开关值 |
| `cachedGrowthBookFeaturesAt` | 跟账号 | 上面开关的拉取时间 |
| `cachedFeatureFlags` | 跟账号 | 功能开关值 |
| `cachedFeatureFlagsAt` | 跟账号 | 上面开关的拉取时间 |
| `cachedExperimentData` | 跟账号 | 账号的实验分组 |
| `cachedExperimentFeatures` | 跟账号 | 账号的实验功能列表 |

### 订阅与计费（subscription）

| key | 处理 | 用途 |
| --- | --- | --- |
| `cachedUsageUtilization` | 跟账号 | 套餐用量数字 |
| `additionalModelCostsCache` | 跟账号 | 各模型费用信息 |
| `additionalModelOptionsCache` | 跟账号 | 账号可选的额外模型选项 |
| `additionalModelOptionsAnsweredAt` | 跟账号 | 回答额外模型选项提示的时间 |
| `modelAccessCache` | 跟账号 | 账号可用的模型列表 |
| `orgModelDefaultCache` | 跟账号 | 组织默认模型 |
| `s1mAccessCache` | 跟账号 | 长上下文模型访问权限 |
| `hasAvailableSubscription` | 跟账号 | 是否有可用订阅 |
| `cachedExtraUsageDisabledReason` | 跟账号 | 额外用量不可用的原因 |
| `overageCreditGrantCache` | 跟账号 | 超额信用额度信息 |
| `apiCreditLinkStatusCache` | 跟账号 | API 信用绑定的状态 |
| `passesEligibilityCache` | 跟账号 | 访客通行证资格 |
| `penguinModeOrgEnabled` | 跟账号 | 组织级功能开关 |

### 隐私（privacy）

| key | 处理 | 用途 |
| --- | --- | --- |
| `groveChoiceSeenAt` | 跟账号 | 各账号看到数据共享选择的时间 |
| `groveConfigCache` | 跟账号 | 该账号的数据共享策略 |
| `trainingConsentSettledAt` | 跟账号 | 训练数据同意处理时间，按 `<账号UUID>/<组织UUID>` 记录；保存/切换时只保留当前账号自己的条目 |

### 使用习惯与计数（usage）

| key | 处理 | 用途 |
| --- | --- | --- |
| `numStartups` | 跟账号 | Claude Code 启动次数 |
| `btwUseCount` | 跟账号 | `/btw` 使用次数 |
| `promptQueueUseCount` | 跟账号 | 排队提示词的次数 |
| `slackAppInstallCount` | 跟账号 | Slack 应用安装提示次数 |
| `autoPermissionsNotificationCount` | 跟账号 | 自动权限通知次数 |
| `ideHintShownCount` | 跟账号 | IDE 提示展示次数 |
| `closedIssuesLastChecked` | 跟账号 | 上次检查已关闭 issue 的时间 |
| `lastPlanModeUse` | 跟账号 | 上次使用计划模式的时间 |
| `opusProMigrationTimestamp` | 跟账号 | Opus Pro 迁移运行时间 |
| `routineFiredWatermark` | 跟账号 | 上次定时任务触发时间；`new` 设为当前时间 |
| `skillUsage` | 跟账号 | 各技能使用次数 |
| `toolUsage` | 跟账号 | 各工具使用次数 |
| `pluginUsage` | 跟账号 | 各插件使用次数 |
| `agentLastUsed` | 跟账号 | 各 agent 上次使用时间 |
| `feedbackSurveyState` | 跟账号 | 反馈问卷进度 |
| `tipsHistory` | 跟账号 | 各条提示上次展示时间 |
| `tipLifetimeShownCounts` | 跟账号 | 各条提示累计展示次数 |
| `tipsHistoryByCommand` | 跟账号 | 按命令记录的提示历史 |
| `lastShownEmergencyTip` | 跟账号 | 上次展示的紧急提示 |
| `companion` | 跟账号 | 伴侣角色状态 |
| `hasUsedStash` | 跟账号 | 是否用过提示暂存 |
| `hasUsedRemoteControl` | 跟账号 | 是否用过 Remote Control |
| `hasUsedAgentsFleet` | 跟账号 | 是否用过 agents fleet |
| `hasOpenedAgentsView` | 跟账号 | 是否打开过 agents 视图 |
| `lspRecommendationIgnoredCount` | 跟账号 | 忽略 LSP 插件推荐的次数 |
| `promptSuggestionUnusedStreak` | 跟账号 | 连续未采用提示建议的次数 |
| `feedbackDraftsTurnOffPromptDeclines` | 跟账号 | 拒绝关闭反馈草稿提示的次数 |
| `hasSeenTasksHint` | 跟账号 | 是否看过任务提示 |
| `hasSeenAutoModeEntryWarning` | 跟账号 | 是否看过进入自动模式的警告 |
| `hasSeenAutoModeOutsideReadPrompt` | 跟账号 | 是否看过自动模式读取项目外文件的提示 |
| `effortCalloutV2Dismissed` | 跟账号 | 是否关闭了 effort 说明 |
| `remoteDialogSeen` | 跟账号 | 是否看过远程会话对话框 |
| `hasCompletedClaudeInChromeOnboarding` | 跟账号 | 是否完成 Claude in Chrome 引导 |

### 项目历史（project history）

| key | 处理 | 用途 |
| --- | --- | --- |
| `projects` | 跟账号 | 每个文件夹的历史、信任状态、允许的工具和 MCP 选择；`new` 只保留 MCP 定义和选择 |
| `githubRepoPaths` | 跟账号 | GitHub 仓库到本地克隆目录的映射 |

### 跨账号聚合（cross-account）——全部丢弃

这些 key 在一个值里装着本机多个账号/组织的信息，切换时绝不带走，用来保证账号隔离。

| key | 处理 | 用途 |
| --- | --- | --- |
| `knownAccounts` | 丢弃 | 本机登录过的所有账号（邮箱、组织），按账号 UUID 索引 |
| `metricsStatusCacheByPrincipal` | 丢弃 | 按账号/组织索引的指标上报状态 |
| `privacyCheckupCache` | 丢弃 | 按账号索引的隐私检查状态 |
| `privacyCheckupShown` | 丢弃 | 按账号索引的隐私检查展示时间 |
| `passesLastSeenByOrg` | 丢弃 | 按组织索引的访客通行证剩余次数 |
| `lowerAutoWindowAskedOf` | 丢弃 | 被问过缩小自动压缩窗口的账号 |
| `lowerAutoWindowToldTo` | 丢弃 | 被告知缩小自动压缩窗口的账号 |
| `lowerAutoWindowAnsweredBy` | 丢弃 | 回答过缩小自动压缩窗口问题的账号 |

### 公用配置（shared）

| key | 处理 | 用途 |
| --- | --- | --- |
| `mcpServers` | 公用 | 用户级 MCP 服务器定义 |
| `installMethod` | 公用 | 安装方式（如 native） |
| `autoUpdates` | 公用 | 是否自动更新 |
| `autoUpdatesProtectedForNative` | 公用 | native 安装的自动更新保护 |
| `versionBeforeUpdate` | 公用 | 上次更新前的版本 |
| `lastClawdEntranceVersion` | 公用 | 上次播放开场动画的版本 |
| `migrationVersion` | 公用 | 本机已执行的设置迁移版本 |
| `opusProMigrationComplete` | 公用 | 模型设置迁移是否完成 |
| `sonnet46PickMoveDone` | 跟账号 | Sonnet 4.6 模型选择迁移是否完成（按账号区分，`new` 删除） |
| `sonnet1m45MigrationComplete` | 公用 | 模型设置迁移是否完成 |
| `unpinOpus47LaunchEffort` | 公用 | 固定 effort 设置迁移是否完成 |
| `unpinOpus48LaunchEffort` | 公用 | 固定 effort 设置迁移是否完成 |
| `hasResetAutoModeOptInForDefaultOffer` | 公用 | 是否重置过自动模式 opt-in；保持公用避免切换时重跑 |
| `autoConnectIde` | 公用 | 自动连接 IDE |
| `agentPushNotifEnabled` | 公用 | agent 推送通知 |
| `claudeInChromeDefaultEnabled` | 公用 | 默认启用 Claude in Chrome |
| `companionMuted` | 公用 | 伴侣角色静音 |
| `copyOnSelect` | 公用 | 选中即复制 |
| `deepLinkTerminal` | 公用 | 打开 `claude://` 链接的终端 |
| `diffSidebarOpen` | 公用 | diff 侧栏是否展开 |
| `showSpinnerTree` | 公用 | 是否显示 spinner 树 |
| `workflowSizeGuideline` | 公用 | workflow 规模指引 |
| `claudeCodeHints` | 公用 | Claude Code 推荐过的插件 |
| `pluginUsageLspGraceAppliedIds` | 公用 | 给了 LSP 宽限期的插件 |
| `officialMarketplaceAutoInstallAttempted` | 公用 | 是否尝试自动安装官方插件市场 |
| `officialMarketplaceAutoInstalled` | 公用 | 是否已自动安装官方插件市场 |
