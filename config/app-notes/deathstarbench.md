<!-- oe-app-note:auto:0.4.1/24.03-lts-sp4 -->
## 自动沉淀：0.4.1 / 24.03-lts-sp4

DeathStarBench 仓库的 release tag 统一以 socialNetwork-* 命名（如 socialNetwork-0.4.1），但同一 tag 下包含 hotelReservation、socialNetwork、mediaMicroservices 等多个微服务应用；hotelReservation 是独立 Go module（go 1.18），自带 vendor/ 与 cmd/{attractions,frontend,geo,profile,rate,recommendation,reservation,review,search,user}，用 `GOARCH=<arch> GOBIN=/usr/local/bin go install -mod=vendor ./cmd/...` 可一次性产出全部服务二进制。注意 frontend 的 main 启动时强读 ./config.json（os.Open 失败后后续 jsonFile.Close() 会 nil 引用 panic），镜像未内置 config.json，必须运行时挂载（见 doc/image-info.yml 用法）。
<!-- /oe-app-note:auto -->
