# 家庭作业

仅维护该群。固定模型、管理员权限、本人确认、数学月卷范围及保留期由程序执行。可调选项依次采用当次明确要求、管理员偏好、默认值。管理员偏好仅在服务器。群里发“运行状态”可看加载的代码版本和月报开关。

## 场景规则

rules/ 是机器人自己的场景技能目录。启动校验所有文件，磁盘缓存和模型输入分开。修改后需独立部署重启。conversation 用于对话和出题。grilling 仅用于追问，document 用于出题，schema 仅用于生成或修订。scenes.py 根据当前请求和待确认方案选择 mathematics、english、chinese，可多选。无法确定或首次收到附件时保留学科提示。monthly 仅用于月卷。retention.md 为 JSON 天数，供本地清理读取，不发送给模型。修改期限需同时审核两个清理入口的保护条件。个人历史、附件、群绑定、Key、下载、题库和生产设置均不入库。

## 验证与发布

在 homework 下运行 python3 -B -m unittest discover -s tests。测试容器复用现有 AstrBot 镜像、字体及 ffmpeg。已有环境沿用原 systemd 单元，deploy/units.sh 仅供单独审批的初始化使用。原群的 Native 接口和镜像是运行依赖，两个群独立发布。

1. 干净工作树执行 bash deploy/package.sh 绝对新目录。将代码目录按完整 SHA 放到服务器受限的 /opt/homework-releases 下，核对本地与远端 SHA256SUMS。运维脚本单独核对。先执行候选目录的 service.sh test，使用断网临时数据。核对现网版本、无在途工作和备份空间。
2. 经部署授权，在服务器以 root 执行 bash switch.sh 完整SHA。脚本仅支持收发代码未改变的更新，变化时需另行评估。先备份，再切换 homework-agent。检查 releases.log、服务、容器内 REVISION 及 SHA256SUMS。仅健康检查通过不代表手机已收取。
3. 经回退授权，使用同一脚本传入日志中的 backup-数字。首次历史版本无 REVISION，使用快照时间和文件摘要核验。失败不盲目复发。切换不恢复用户数据。月报开关保持原位。
4. 变更内容见 Git 提交和根 CHANGELOG。两群发布分别记录时间、版本、变更、回退位置和实测项。原群用根目录 tools/group-version.sh original 在服务器查询代码摘要，与本地同一脚本 original 加源码目录的输出核对。源码不一致时逐文件比对，不能用分支名代替实际加载证明。原群回退使用其对应发布记录和备份，保持 Native 登录、队列、群绑定和家庭作业数据。
