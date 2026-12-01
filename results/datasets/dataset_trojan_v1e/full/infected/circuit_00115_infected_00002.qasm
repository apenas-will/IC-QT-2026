OPENQASM 2.0;
include "qelib1.inc";
qreg q[7];
u(0,0,pi/8) q[3];
cx q[3],q[4];
u(0,0,-pi/8) q[4];
cx q[3],q[4];
u(0,0,pi/8) q[4];
