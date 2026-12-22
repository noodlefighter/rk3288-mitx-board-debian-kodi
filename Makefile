ROOTFS ?= build/rootfs.tar
IMAGE ?= output/rk3288-debian-trixie-armhf.img
DTB ?= build/dtb/rk3288-7288mb.dtb
SIZE_MIB ?= 4096
.PHONY: prepare rootfs image verify test inspect
prepare:
	./prepare.sh
rootfs:
	./scripts/build-rootfs.sh $(ROOTFS_ARGS)
image:
	./pack-sd.sh --rootfs $(ROOTFS) --dtb $(DTB) --output $(IMAGE) --size-mib $(SIZE_MIB)
verify:
	python3 scripts/verify-sd.py --manifest $(IMAGE).json
test:
	python3 tests/test_image_tools.py
inspect:
	@test -n "$(DEVICE)" || (echo 'Set DEVICE=/dev/sdX'; exit 1)
	./write-sd.sh --manifest $(IMAGE).json --device $(DEVICE)

KODI_PROFILE ?= native
KODI_BASE_native = build/hevc-kodi/rootfs-native-kodi.tar
KODI_BASE_desktop = build/hevc-kodi/rootfs-media-main10.tar
KODI_BASE ?= $(KODI_BASE_$(KODI_PROFILE))
KODI_ROOTFS ?= build/kodi-zh/rootfs-$(KODI_PROFILE).tar
KODI_DTB ?= build/hevc-kodi/dtb/rk3288-7288mb-media.dtb
KODI_BOOTLOADER ?= cache/bootloader
KODI_IMAGE ?= output/rk3288-debian-trixie-armhf-kodi-$(KODI_PROFILE)-zh-cn.img

.PHONY: kodi-zh-rootfs kodi-zh-image
kodi-zh-rootfs:
	./media/zh-cn/build-rootfs.sh "$(KODI_PROFILE)" "$(KODI_BASE)" "$(KODI_ROOTFS)"
kodi-zh-image:
	./pack-sd.sh --rootfs "$(KODI_ROOTFS)" --dtb "$(KODI_DTB)" --bootloader "$(KODI_BOOTLOADER)" --output "$(KODI_IMAGE)" --size-mib "$(SIZE_MIB)"
	zstd -T4 -5 --keep "$(KODI_IMAGE)"
	zstd -t "$(KODI_IMAGE).zst"
	cd "$$(dirname -- "$(KODI_IMAGE)")" && sha256sum "$$(basename -- "$(KODI_IMAGE)").zst" > "$$(basename -- "$(KODI_IMAGE)").zst.sha256"
