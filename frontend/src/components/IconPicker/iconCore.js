// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/iconCore.js -- T2647: the icons that are there from the first drawing.
//
// The whole lucide library is 143 KB compressed, and every page used to load it to
// draw a dozen icons. These are the ones the panel's old short ids stand for (COMPAT in
// icons.js) and the ones our templates and demos use. Any other icon still works: it
// brings the whole library (iconStore.js), as before.
//
// An icon a template or a demo starts to use belongs on this list:
// frontend/scripts/test_icon_core.cjs says which one is missing.
import {
  Activity, AlarmClock, Archive, Armchair, ArrowLeftRight, ArrowRight, ArrowRightLeft, Award,
  Ban, Banknote, BarChart2, BarChart3, Barcode, Bed, BedDouble, Bell, BellRing, Book, BookOpen,
  Bookmark, Boxes, Briefcase, Building, Building2, CakeSlice, Calendar, CalendarCheck,
  CalendarClock, CalendarDays, CalendarMinus, CalendarOff, CalendarPlus, CalendarRange,
  CalendarX, Camera, Car, ChartColumn, Check, CheckCheck, CheckCircle2, CheckSquare, ChefHat,
  Circle, CircleAlert, CircleCheck, CircleDot, CircleUser, CircleX, Clipboard, ClipboardCheck,
  ClipboardList, ClipboardPlus, Clock, Cloud, Code, Code2, Coffee, Cog, Coins, Columns2,
  Compass, ConciergeBell, Construction, Contact, CookingPot, Copy, CornerDownRight, Cpu,
  CreditCard, Database, DollarSign, Donut, DoorOpen, Droplets, Eraser, Euro, Eye, EyeOff,
  Factory, Fan, FileCheck, FileSignature, FileText, FileUp, Files, Filter, Flag, Flame, Folder,
  FolderKanban, FolderOpen, Forklift, Funnel, GanttChart, Gauge, Gift, Globe, Grid2X2, Grid3x3,
  Hammer, HardHat, Heart, HeartHandshake, HeartOff, History, Home, House, IdCard, Image, Inbox,
  Info, KanbanSquare, Key, KeyRound, Layers, Layout, LayoutDashboard, LayoutGrid, Link, List,
  ListChecks, ListOrdered, ListTree, Lock, Mail, Map, MapPin, MapPinOff, Megaphone,
  MessageCircle, MessageSquare, MessageSquarePlus, Monitor, Moon, Mountain, Music, Navigation,
  Network, Package, PackageCheck, PackageMinus, PackageOpen, PackagePlus, PackageSearch,
  PaintRoller, Palmtree, PanelLeft, PanelsLeftRight, Paperclip, PartyPopper, Pause, PenLine,
  PenTool, Pencil, Phone, PhoneCall, PieChart, Plane, Play, Plus, Printer, QrCode, Receipt,
  ReceiptText, RefreshCw, RotateCcw, RotateCw, Route, Rows2, Sailboat, Salad, Save, Scale,
  ScanBarcode, ScanLine, Scissors, Search, Send, Server, Settings, Shapes, Share2, Shield,
  ShieldAlert, ShieldCheck, ShoppingBag, ShoppingCart, Signature, Smile, Soup, Sparkles, Split,
  Square, Star, Stethoscope, Store, Summary, Sun, Sunrise, Table, Tag, Tags, Target, Text,
  Timer, ToggleRight, Trees, TrendingDown, TrendingUp, TriangleAlert, Trophy, Truck, Type,
  Undo2, Unlock, User, UserCheck, UserCog, UserPlus, UserRound, UserX, Users, Utensils,
  UtensilsCrossed, Wallet, Warehouse, Wheat, Wifi, Workflow, Wrench, XCircle, Zap,
} from 'lucide-react';

export const ICON_CORE = {
  Activity, AlarmClock, Archive, Armchair, ArrowLeftRight, ArrowRight, ArrowRightLeft, Award,
  Ban, Banknote, BarChart2, BarChart3, Barcode, Bed, BedDouble, Bell, BellRing, Book, BookOpen,
  Bookmark, Boxes, Briefcase, Building, Building2, CakeSlice, Calendar, CalendarCheck,
  CalendarClock, CalendarDays, CalendarMinus, CalendarOff, CalendarPlus, CalendarRange,
  CalendarX, Camera, Car, ChartColumn, Check, CheckCheck, CheckCircle2, CheckSquare, ChefHat,
  Circle, CircleAlert, CircleCheck, CircleDot, CircleUser, CircleX, Clipboard, ClipboardCheck,
  ClipboardList, ClipboardPlus, Clock, Cloud, Code, Code2, Coffee, Cog, Coins, Columns2,
  Compass, ConciergeBell, Construction, Contact, CookingPot, Copy, CornerDownRight, Cpu,
  CreditCard, Database, DollarSign, Donut, DoorOpen, Droplets, Eraser, Euro, Eye, EyeOff,
  Factory, Fan, FileCheck, FileSignature, FileText, FileUp, Files, Filter, Flag, Flame, Folder,
  FolderKanban, FolderOpen, Forklift, Funnel, GanttChart, Gauge, Gift, Globe, Grid2X2, Grid3x3,
  Hammer, HardHat, Heart, HeartHandshake, HeartOff, History, Home, House, IdCard, Image, Inbox,
  Info, KanbanSquare, Key, KeyRound, Layers, Layout, LayoutDashboard, LayoutGrid, Link, List,
  ListChecks, ListOrdered, ListTree, Lock, Mail, Map, MapPin, MapPinOff, Megaphone,
  MessageCircle, MessageSquare, MessageSquarePlus, Monitor, Moon, Mountain, Music, Navigation,
  Network, Package, PackageCheck, PackageMinus, PackageOpen, PackagePlus, PackageSearch,
  PaintRoller, Palmtree, PanelLeft, PanelsLeftRight, Paperclip, PartyPopper, Pause, PenLine,
  PenTool, Pencil, Phone, PhoneCall, PieChart, Plane, Play, Plus, Printer, QrCode, Receipt,
  ReceiptText, RefreshCw, RotateCcw, RotateCw, Route, Rows2, Sailboat, Salad, Save, Scale,
  ScanBarcode, ScanLine, Scissors, Search, Send, Server, Settings, Shapes, Share2, Shield,
  ShieldAlert, ShieldCheck, ShoppingBag, ShoppingCart, Signature, Smile, Soup, Sparkles, Split,
  Square, Star, Stethoscope, Store, Summary, Sun, Sunrise, Table, Tag, Tags, Target, Text,
  Timer, ToggleRight, Trees, TrendingDown, TrendingUp, TriangleAlert, Trophy, Truck, Type,
  Undo2, Unlock, User, UserCheck, UserCog, UserPlus, UserRound, UserX, Users, Utensils,
  UtensilsCrossed, Wallet, Warehouse, Wheat, Wifi, Workflow, Wrench, XCircle, Zap,
};
