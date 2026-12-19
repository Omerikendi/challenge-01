"""YOLOX-nano deney dosyası: 2 sınıf (catlak, cukur), 416x416, TIDL'e uygun katmanlar.

Megvii YOLOX'taki nano modelinden üç değişiklik:
  * SiLU yerine ReLU (TIDL'de en verimli aktivasyon)
  * Focus (dilimleme) katmanı yerine 3x3/2 konvolüsyon
  * SPP'deki 5/9/13 max-pool yerine art arda 3x3 max-pool (matematiksel olarak aynı sonuç)
TI'ın "ti_lite" modellerinde yaptığı değişikliklerle aynı yaklaşım.

Megvii YOLOX reposunun içinden çalıştırılır:
  python tools/train.py -f <bu dosya> -d 1 -b 32 --fp16 -c yolox_nano.pth
"""
import os

import torch.nn as nn

from yolox.exp import Exp as BaseExp


class ArdisikMaxPool(nn.Module):
    """kxk max-pool'u (k-1)/2 adet 3x3 pool ile yapar."""

    def __init__(self, k):
        super().__init__()
        self.pool = nn.Sequential(*[nn.MaxPool2d(3, 1, 1) for _ in range((k - 1) // 2)])

    def forward(self, x):
        return self.pool(x)


class Exp(BaseExp):
    def __init__(self):
        super().__init__()
        self.num_classes = 2
        self.depth = 0.33
        self.width = 0.25
        self.act = "relu"
        self.input_size = (416, 416)
        self.test_size = (416, 416)
        self.random_size = (12, 14)  # 384-448; geniş aralık 6 GB GPU'da çok yavaş
        self.mosaic_scale = (0.5, 1.5)
        self.mosaic_prob = 0.5
        self.mixup_prob = 0.0
        self.enable_mixup = False
        self.hsv_prob = 1.0
        self.flip_prob = 0.5

        self.max_epoch = int(os.environ.get("RP_EPOCH", 40))
        self.no_aug_epochs = 5
        self.warmup_epochs = 2
        self.eval_interval = 5
        self.print_interval = int(os.environ.get("RP_PRINT", 50))
        self.basic_lr_per_img = 0.01 / 64.0

        self.data_dir = os.environ.get("RP_VERI", "data/coco")
        self.train_ann = "instances_train2017.json"
        self.val_ann = "instances_val2017.json"
        self.data_num_workers = int(os.environ.get("RP_WORKERS", 4))
        self.exp_name = "roadpatch_nano_relu"

    def get_model(self, sublinear=False):
        def init_yolo(M):
            for m in M.modules():
                if isinstance(m, nn.BatchNorm2d):
                    m.eps = 1e-3
                    m.momentum = 0.03

        if "model" not in self.__dict__:
            from yolox.models import YOLOX, YOLOPAFPN, YOLOXHead
            from yolox.models.network_blocks import BaseConv

            in_channels = [256, 512, 1024]
            backbone = YOLOPAFPN(self.depth, self.width, in_channels=in_channels,
                                 act=self.act, depthwise=True)
            head = YOLOXHead(self.num_classes, self.width, in_channels=in_channels,
                             act=self.act, depthwise=True)

            dark = backbone.backbone
            stem_cikis = dark.stem.conv.conv.out_channels
            dark.stem = BaseConv(3, stem_cikis, 3, 2, act=self.act)

            spp = dark.dark5[1]
            spp.m = nn.ModuleList([ArdisikMaxPool(k) for k in (5, 9, 13)])

            self.model = YOLOX(backbone, head)

        self.model.apply(init_yolo)
        self.model.head.initialize_biases(1e-2)
        return self.model
