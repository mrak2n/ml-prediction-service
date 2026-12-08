terraform {
  required_version = ">= 1.7, < 2.0"
  required_providers {
    proxmox = {
      source  = "bpg/proxmox"
      version = "0.125.1"
    }
  }
}

provider "proxmox" {}

locals {
  guests = {
    db = {
      id      = 101
      name    = "vm1-db"
      memory  = 2048
      address = "10.10.10.101"
      mac     = "BC:24:11:2E:00:AA"
      tags    = ["db", "ml-project"]
    }
    app = {
      id      = 102
      name    = "vm2-app"
      memory  = 4096
      address = "10.10.10.102"
      mac     = "BC:24:11:7C:9F:A1"
      tags    = ["app", "ml-project"]
    }
  }
}

import {
  for_each = local.guests
  to       = proxmox_virtual_environment_vm.service[each.key]
  id       = "pve/${each.value.id}"
}

resource "proxmox_virtual_environment_vm" "service" {
  for_each            = local.guests
  node_name           = "pve"
  vm_id               = each.value.id
  name                = each.value.name
  machine             = "virt"
  bios                = "ovmf"
  tags                = each.value.tags
  on_boot             = false
  scsi_hardware       = "virtio-scsi-single"
  reboot_after_update = false

  agent {
    enabled = true
    wait_for_ip {
      disabled = true
    }
  }

  cpu {
    architecture = "aarch64"
    cores        = 2
    type         = "host"
  }

  memory {
    dedicated = each.value.memory
  }

  network_device {
    bridge      = "vmbr1"
    model       = "virtio"
    mac_address = each.value.mac
  }

  lifecycle {
    prevent_destroy = true
    # Proxmox keeps the existing disks and cloud-init configuration.
    ignore_changes = [
      boot_order, disk, efi_disk, initialization, operating_system, serial_device, vga,
    ]
  }
}

output "db_ip" {
  value = local.guests.db.address
}

output "app_ip" {
  value = local.guests.app.address
}
