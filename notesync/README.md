# NoteSync - 本地优先笔记同步后端

基于 Django 5.x + Django REST Framework 构建的本地优先笔记应用同步后端。

## 快速开始

### 使用 Docker 启动

```bash
docker build -t notesync .
docker run -d -p 18065:8000 --name docker-question-065 notesync
```

服务将运行在 `http://127.0.0.1:18065`

## API 接口

所有接口都需要 `X-Device-Id` 请求头来标识设备身份。

### 1. 拉取增量变更

**GET** `/api/pull/?last_sync_version={version}`

**请求示例：**
```bash
curl -H "X-Device-Id: my-device-001" \
     "http://127.0.0.1:18065/api/pull/?last_sync_version=0"
```

### 2. 推送本地变更

**POST** `/api/push/`

**请求示例：**
```bash
curl -X POST \
     -H "X-Device-Id: my-device-001" \
     -H "Content-Type: application/json" \
     -d '{"changes": [{"id": "11111111-1111-1111-1111-111111111111", "title": "New Note", "content": "Hello World", "tags": ["test"], "version": 1, "is_deleted": false}]}' \
     http://127.0.0.1:18065/api/push/
```

### 3. 获取同步状态

**GET** `/api/status/`

**请求示例：**
```bash
curl -H "X-Device-Id: my-device-001" \
     http://127.0.0.1:18065/api/status/
```

## 运行测试

```bash
docker exec docker-question-065 pytest
```